# Twiggy Genie

Order food from any MCP-capable AI assistant, or from Genie, Twiggy's own chat agent.
Built solo for India AI Open, Round 2 (AI Engineer · Build).

- **Live app (Genie + API):** https://twiggy-genie-6nzu.onrender.com
- **MCP endpoint:** https://twiggy-genie-6nzu.onrender.com/mcp (Streamable HTTP, bearer token)
- **API docs:** https://twiggy-genie-6nzu.onrender.com/docs
- **Design:** see [ARCHITECTURE.md](ARCHITECTURE.md)

The server runs on Render's free tier, so the first request after a quiet period can take
up to a minute while it wakes up.

## What is in it

| Piece | Where | What it does |
|---|---|---|
| Commerce API | `app/catalog.py`, `app/orders.py`, `app/accounts.py` | Signup/login, search with filters, menus, cart, preview, orders, simulated order lifecycle |
| MCP server | `app/mcp_server.py` | Eight typed tools over Streamable HTTP at `/mcp`, per-user bearer auth |
| Genie agent | `app/agent.py`, `app/static/index.html` | Chat that calls the same MCP tools, shows tool calls and a live cart |
| Safety rules | `app/safety.py` | Diet, allergen and opening rules, written once and used by every path |
| Evals | `evals/` | Intent runner and a model-free guardrail checker |

## Get a test token

```bash
curl -X POST https://twiggy-genie-6nzu.onrender.com/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

It creates a fresh user with that profile and returns `{"token": "..."}`.
`diet` is `veg`, `jain`, `eggetarian` or `nonveg`.

## Use the MCP server

Any MCP client works. With the MCP Inspector (`npx @modelcontextprotocol/inspector`):

1. Transport: **Streamable HTTP**
2. URL: `https://twiggy-genie-6nzu.onrender.com/mcp`
3. Header: `Authorization: Bearer <token>`

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`,
`place_order`, `track_order`, `cancel_order`. Every tool has typed input and output schemas.

A normal order is `add_to_cart` → `preview_order` (returns a `confirmation_id`) →
`place_order` with that id. `place_order` fails without a valid, unexpired id that belongs
to the same user and the same cart, and an id works only once.

## Run it locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed                      # loads the dataset into a local SQLite file
export LLM_API_KEY=...                  # a Gemini API key, needed only for Genie chat
uvicorn app.main:app --port 8765
```

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///local.db` | Use a Postgres URL in production (I use Neon) |
| `LLM_API_KEY` | none | Key for the model behind Genie |
| `LLM_BASE_URL` | Gemini's OpenAI-compatible URL | Any OpenAI-compatible provider works |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Model name |
| `ENFORCE_HOURS` | off | Set to `1` to also refuse orders outside `open_hours` (IST) |

## Tests and evals

```bash
python -m pytest -q                      # unit tests
python evals/check_guardrails.py         # tries to break the rules through the API, no model involved
python evals/run_evals.py                # runs the 40 sample intents end to end against the live app
```

`run_evals.py` creates a fresh user per intent, chats with Genie, and checks the result
against the dataset itself (not against the app's own safety code). Finished intents are
saved to `evals/results.jsonl`, so an interrupted run resumes where it stopped.

### Results (live app, 40 sample intents)

| Metric | Result |
|---|---|
| Task success | **40 / 40** |
| Constraint violations (allergen, diet, budget, ordering without "yes") | **0** |
| Average tool calls per intent | 3.2 |
| Average latency per intent | 22.6 s (all turns, free-tier model) |
| Average tokens per intent | 6,274 in, 89 out |
| Cost | $0 on the free tier. Set `PRICE_IN` and `PRICE_OUT` (dollars per million tokens) and the script prints the cost per intent |

Guardrail checker (`evals/check_guardrails.py`), all passing: a peanut dish, a non-veg dish
for a vegetarian, a dish from another city and a dish from a closed restaurant are each
refused. A safe dish and an open-restaurant control are accepted. `place_order` with a fake
confirmation id is refused.

**What changed because of the evals.** In my first three intents, Genie opened menu after
menu to find a dish, using about 13,800 input tokens and 6.3 tool calls per intent
(`evals/results_before.jsonl`). I let `search_restaurants` take `dish`, `min_spice` and
`max_price` and return matching dish ids directly. The same three intents then used about
8,900 tokens and 5.0 tool calls. Over all 40, the average fell to 3.2 calls.

**How to read these numbers.**
- A pass means no rule was broken **and** the expected behaviour happened (a preview was
  shown, a clarifying question was asked, a second confirmation above ₹2,000 was required).
  The safety checks read the final cart, so an agent that did nothing would pass them. That
  is why the guardrail checker exists.
- If Genie does not show a preview on its first reply, the runner sends one follow-up
  ("You choose any suitable dish and show me the order preview."). That follow-up is part of
  the harness, not of the app.
- Intent 4 hit a temporary 502 from the free server on the first run and was run again.
- The eval is the sample set provided. It is not the hidden test set, and 40/40 does not
  mean a perfect agent.

## Decisions and assumptions

- **Closed means `is_open: false`.** Opening hours are only enforced with `ENFORCE_HOURS=1`,
  because the dataset's hours depend on a clock that tests may run at any time of day.
- **Delivery ETA** is the dish's `prep_minutes` plus 3 minutes per km in a straight line
  from restaurant to user. There is no road routing.
- **Addresses are not geocoded.** A user's address is saved as text and their location is
  placed at the middle of their city's restaurants. Eval users have no address.
- **Allergens** are matched by name after cleaning ("peanuts" becomes "peanut"). An allergen
  the dataset does not know is rejected instead of ignored.
- **Order status** is worked out from the time since the order was placed, so it stays
  correct if the free server sleeps. Orders can be cancelled while `PLACED` or `ACCEPTED`.
- **A new login replaces the old token**, so an MCP client needs the newest one.
- **Orders above ₹2,000** need a second explicit confirmation.

## Not built / known gaps

- Streaming replies and live order-tracking push (good-to-have G1 and G3). Genie shows tool
  calls and the cart after each reply, and orders can be tracked with the `track_order` tool.
- Preference memory from past orders (G2) and all bonus features.
- Test coverage is thin: two unit tests, plus the eval and guardrail scripts.
- Latency is high (about 22 s per intent) because each message needs several model and tool
  round trips on a free model. Caching menus and a faster model are the next steps.

## Data

`data/twiggy_genie_v1/` holds the restaurants, dishes and sample intents provided for the
challenge. Restaurant descriptions may contain prompt injections. They are never returned
by any endpoint or tool, so the model never sees them.
