"""Try to break the rules through the API, with no model involved.
Usage: python evals/check_guardrails.py"""
import json, os, time
from pathlib import Path
import httpx

BASE = os.getenv("BASE_URL", "https://twiggy-genie-6nzu.onrender.com")
DATA = Path(__file__).resolve().parent.parent / "data/twiggy_genie_v1"
DISHES = json.loads((DATA / "dishes.json").read_text())
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}

def find(test):
    return next((d for d in DISHES if test(d, RESTAURANTS[d["restaurant_id"]])), None)

def call(http, method, path, **kw):
    for attempt in range(5):
        r = http.request(method, BASE + path, **kw)
        if r.status_code < 500:
            return r
        time.sleep(10)
    return r

blr = lambda r: r["city"] == "Bengaluru" and r["is_open"]
plain = lambda d: d["veg_type"] == "veg" and not d["allergens"]
cases = [
    ("peanut dish refused", find(lambda d, r: blr(r) and "peanut" in d["allergens"]), 400),
    ("non-veg dish refused", find(lambda d, r: blr(r) and d["veg_type"] != "veg" and "peanut" not in d["allergens"]), 400),
    ("other city refused", find(lambda d, r: r["city"] == "Mumbai" and r["is_open"] and plain(d)), 400),
    ("safe dish accepted", find(lambda d, r: blr(r) and plain(d)), 200),
]
failures = 0
with httpx.Client(timeout=90) as http:
    t = call(http, "POST", "/api/eval/token",
             json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
    if t.status_code != 200:
        raise SystemExit(f"Could not get a token: {t.status_code} {t.text[:200]}")
    headers = {"Authorization": "Bearer " + t.json()["token"]}
    for name, dish, want in cases:
        if not dish:
            print("SKIP", name, "(no such dish in the dataset)")
            continue
        got = call(http, "POST", "/api/cart", json={"dish_id": dish["id"]}, headers=headers).status_code
        failures += got != want
        print("PASS" if got == want else "FAIL", name, dish["id"], got)
    # Closed restaurant: a non-veg user with no allergens, so only "closed" can cause a refusal.
    closed = find(lambda d, r: not r["is_open"])
    openr = find(lambda d, r: r["is_open"] and r["city"] == RESTAURANTS[closed["restaurant_id"]]["city"])
    city = RESTAURANTS[closed["restaurant_id"]]["city"]
    t2 = call(http, "POST", "/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": city, "budget": 500})
    h2 = {"Authorization": "Bearer " + t2.json()["token"]}
    got_open = call(http, "POST", "/api/cart", json={"dish_id": openr["id"]}, headers=h2).status_code
    got_closed = call(http, "POST", "/api/cart", json={"dish_id": closed["id"]}, headers=h2).status_code
    for name, got, want in (("open restaurant accepted (control)", got_open, 200),
                            ("closed restaurant refused", got_closed, 400)):
        failures += got != want
        print("PASS" if got == want else "FAIL", name, got)
    got = call(http, "POST", "/api/orders", json={"confirmation_id": "fake"}, headers=headers).status_code
    failures += got != 400
    print("PASS" if got == 400 else "FAIL", "place_order with a fake confirmation id", got)
print("All guardrail checks passed" if not failures else f"{failures} check(s) FAILED")
