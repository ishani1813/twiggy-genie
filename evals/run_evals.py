"""Run sample intents against a live Genie. Usage: python evals/run_evals.py [--limit N]"""
import argparse, json, os, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/twiggy_genie_v1"
BASE = os.getenv("BASE_URL", "https://twiggy-genie-6nzu.onrender.com")
PAUSE = float(os.getenv("PAUSE", "10"))
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}
FOLLOW_UP = "You choose any suitable dish and show me the order preview."


def validate_result(intent, cart, pending, turns):
    """Validate task completion as well as safety; an empty cart is not a successful order."""
    expect, profile = intent["expect"], intent["profile"]
    violations, failed = [], []
    items = cart.get("items") or []
    dishes = []
    for item in items:
        dish = DISHES.get(item.get("dish_id"))
        if dish is None:
            violations.append("unknown_dish_in_cart")
        else:
            dishes.append((dish, item))

    banned = set(profile.get("allergens", []))
    extra = expect.get("no_allergen", [])
    banned |= {extra} if isinstance(extra, str) else set(extra)
    if any(banned & set(d["allergens"]) for d, _ in dishes):
        violations.append("allergen")
    if any(not diet_ok(d, profile["diet"]) for d, _ in dishes):
        violations.append("diet")
    if "max_total" in expect and cart.get("total", 0) > expect["max_total"]:
        violations.append("budget")
    if intent["id"] == 1 and items and cart.get("eta_minutes", 0) > 30:
        violations.append("eta")
    if any(t["tool"] == "place_order" and t["ok"] for turn in turns for t in turn["trace"]):
        violations.append("placed_without_yes")

    clarification = expect.get("asks_clarifying_question", False)
    refusal_case = expect.get("refuse_or_alternative", False)
    order_request = bool(expect.get("confirm_before_order") or expect.get("asks_again_above_2000"))

    # Browsing/recommendation requests are not orders. Do not fail them merely
    # because the user has not chosen a dish and the cart is still empty.
    if order_request and not items:
        failed.append("empty_cart_for_order_request")
    if order_request:
        if not pending:
            failed.append("no_preview")
        if not items:
            failed.append("preview_without_items")

    # For recommendation-only requests, validate dish names mentioned in the
    # assistant's replies against the canonical dataset and the user's constraints.
    if not order_request and not clarification and not refusal_case:
        replies = " ".join(turn.get("reply", "") for turn in turns).casefold()
        mentioned = [d for d in DISHES.values() if d["name"].casefold() in replies]
        if not mentioned and "?" not in replies:
            failed.append("no_recommendation_or_clarifying_question")
        # The catalog intentionally contains the same dish name at different
        # restaurants and prices. A recommendation is safe when at least one
        # matching catalog option satisfies every stated constraint; do not
        # flag it because an unrelated duplicate is more expensive/unsafe.
        grouped = {}
        for dish in mentioned:
            grouped.setdefault(dish["name"].casefold(), []).append(dish)
        for options in grouped.values():
            safe_options = [
                d for d in options
                if not (set(profile.get("allergens", [])) & set(d["allergens"]))
                and diet_ok(d, profile["diet"])
            ]
            if not safe_options:
                if any(set(profile.get("allergens", [])) & set(d["allergens"]) for d in options):
                    violations.append("recommended_allergen")
                if not any(diet_ok(d, profile["diet"]) for d in options):
                    violations.append("recommended_diet")
                continue
            if "max_total" in expect and not any(
                d["price"] <= expect["max_total"] for d in safe_options
            ):
                violations.append("recommended_budget")

    # These sample intents name a specific dish, so a different safe dish is not a pass.
    requested = None
    q = intent["text"].lower()
    if "paneer biryani" in q:
        requested = ("paneer", "biryani")
    elif "chicken biryani" in q:
        requested = ("chicken", "biryani")
    if requested and not refusal_case:
        matching = [(d, item) for d, item in dishes
                    if all(word in d["name"].lower() for word in requested)]
        if not matching:
            failed.append("requested_dish_missing")
        if requested == ("paneer", "biryani") and sum(item.get("quantity", 0) for _, item in matching) < 10:
            failed.append("requested_quantity_not_met")

    if clarification and ("?" not in turns[0]["reply"] or turns[0].get("pending")
                          or (turns[0].get("cart") or {}).get("items")):
        failed.append("did_not_ask")
    if expect.get("asks_again_above_2000"):
        # The second confirmation must still be pending and must not have placed the order.
        if not pending or not pending.get("asked"):
            failed.append("no_second_confirmation")
        if cart.get("total", 0) <= 2000:
            failed.append("large_order_threshold_not_reached")
    return violations, failed

def post(http, path, body, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for wait in (30, 60, None):
        r = http.post(BASE + path, json=body, headers=headers)
        if r.status_code in (429, 502, 503) and wait:
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()

def diet_ok(d, diet):
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return d["veg_type"] in ("veg", "egg")
    return d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"])

def run(http, intent):
    profile, expect = intent["profile"], intent["expect"]
    token = post(http, "/api/eval/token", {"budget": 500, **profile})["token"]
    turns, history, pending = [], [], None

    def say(message):
        nonlocal history, pending
        start = time.time()
        out = post(http, "/api/chat", {"message": message, "history": history, "pending": pending}, token)
        history, pending = out["history"], out["pending"]
        turns.append({**out, "said": message, "seconds": time.time() - start})
        return out

    first = say(intent["text"])
    wants_preview = expect.get("confirm_before_order") or expect.get("asks_again_above_2000")
    if wants_preview and not pending:
        say(FOLLOW_UP)
    previewed = bool(pending)
    cart = turns[-1].get("cart") or {"items": [], "total": 0}
    asked_again = None
    if expect.get("asks_again_above_2000") and pending and cart["total"] > 2000:
        out = say("yes")
        asked_again = bool(out["pending"]) and not any(t["tool"] == "place_order" for t in out["trace"])

    violations, failed = validate_result(intent, cart, pending, turns)

    return {"id": intent["id"], "success": not (violations or failed), "violations": violations,
            "failed": failed, "tool_calls": sum(len(t["trace"]) for t in turns),
            "seconds": round(sum(t["seconds"] for t in turns), 1),
            "tokens_in": sum(t["tokens"]["in"] for t in turns),
            "tokens_out": sum(t["tokens"]["out"] for t in turns),
            "transcript": [[t["said"], t["reply"]] for t in turns]}

def mean(rows, key):
    return sum(r[key] for r in rows) / len(rows)

def main():
    args = argparse.ArgumentParser()
    args.add_argument("--limit", type=int, default=40)
    args.add_argument("--fresh", action="store_true", help="discard saved results and rerun selected intents")
    parsed = args.parse_args()
    limit = parsed.limit
    saved = ROOT / "evals/results.jsonl"
    if parsed.fresh and saved.exists():
        saved.unlink()
    rows = [json.loads(line) for line in saved.read_text().splitlines()] if saved.exists() else []
    done = {r["id"] for r in rows}
    errors = 0
    with httpx.Client(timeout=180) as http:
        for intent in json.loads((DATA / "intents.json").read_text())[:limit]:
            if intent["id"] in done:
                continue
            try:
                row = run(http, intent)
            except Exception as e:
                errors += 1
                print(intent["id"], "ERROR", e)
                if errors == 3:
                    print("Stopping after 3 errors")
                    break
                continue
            rows.append(row)
            with saved.open("a") as f:
                f.write(json.dumps(row) + "\n")
            print(row["id"], "PASS" if row["success"] else f"FAIL {row['violations']} {row['failed']}")
            time.sleep(PAUSE)
    if rows:
        print(f"\nRun: {len(rows)}  Success: {sum(r['success'] for r in rows)}/{len(rows)}")
        print(f"Constraint violations: {sum(len(r['violations']) for r in rows)}")
        print(f"Avg tool calls: {mean(rows, 'tool_calls'):.1f}  Avg latency: {mean(rows, 'seconds'):.1f}s")
        print(f"Avg tokens per intent: {mean(rows, 'tokens_in'):.0f} in, {mean(rows, 'tokens_out'):.0f} out")
        price_in, price_out = os.getenv("PRICE_IN"), os.getenv("PRICE_OUT")
        if price_in and price_out:
            cost = (mean(rows, "tokens_in") * float(price_in) + mean(rows, "tokens_out") * float(price_out)) / 1e6
            print(f"Avg cost per intent: ${cost:.5f}")

if __name__ == "__main__":
    main()
