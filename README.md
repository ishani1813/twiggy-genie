# Twiggy Genie

Order food from any MCP-capable AI assistant, or from Genie, Twiggy's own chat agent.
Built solo for India AI Open, Round 2 (AI Engineer · Build).

- **Live app (Genie + API):** https://twiggy-genie-6nzu.onrender.com
- **MCP endpoint:** https://twiggy-genie-6nzu.onrender.com/mcp (Streamable HTTP, bearer token)
- **API docs:** https://twiggy-genie-6nzu.onrender.com/docs
- **Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **API + MCP reference:** [API_REFERENCE.md](API_REFERENCE.md)
- **Environment + deployment:** [DEPLOYMENT.md](DEPLOYMENT.md)
- **Demo walkthrough:** [DEMO_GUIDE.md](DEMO_GUIDE.md)

The server runs on Render's free tier, so the first request after a quiet period can take
up to a minute while it wakes up.

## What is in it

| Piece | Where | What it does |
|---|---|---|
| Commerce API | `app/catalog.py`, `app/orders.py`, `app/accounts.py` | Signup/login, search with filters, menus, cart, preview, orders, simulated order lifecycle |
| MCP server | `app/mcp_server.py` | Eight typed tools over Streamable HTTP at `/mcp`, per-user bearer auth |
| Genie agent | `app/agent.py`, `app/static/index.html` | Chat that calls the same MCP tools, shows tool calls and a live cart |
| Safety rules | `app/safety.py` | Diet, allergen and opening rules, written once and used by every path |
| Evals | `evals/` | 40-intent runner and a model-free guardrail checker |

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

## Documentation map

- [API_REFERENCE.md](API_REFERENCE.md) — REST endpoints, request parameters, authentication, response shapes and all eight MCP tool contracts.
- [ARCHITECTURE.md](ARCHITECTURE.md) — service architecture, data model, Mermaid ER diagram, safety and order flow.
- [DEPLOYMENT.md](DEPLOYMENT.md) — runtime, environment variables, Render configuration and CI/evaluation workflows.
- [DEMO_GUIDE.md](DEMO_GUIDE.md) — recording plan, reliable prompts and final manual regression checklist.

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
| `DATABASE_URL` | `sqlite:///local.db` | Use a Postgres URL in production (the deployed app uses Neon) |
| `LLM_API_KEY` | none | Key for the model behind Genie |
| `LLM_BASE_URL` | Gemini's OpenAI-compatible URL | Any OpenAI-compatible provider works |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Model name |
| `ENFORCE_HOURS` | off | Set to `1` to also refuse orders outside `open_hours` (IST) |

## Tests and evaluations

Run locally:

```bash
python -m pytest -q
python evals/check_guardrails.py
python evals/run_evals.py --fresh --limit 40
```

The GitHub Actions workflow runs unit tests and a separate Streamable HTTP integration test
against a locally started server. That integration test initializes a real MCP client,
checks authentication, discovers the eight tools, and exercises search, menu, cart, preview,
place, track and cancel flows in an isolated CI database.

### Latest verified results

- **Unit tests:** latest CI run passed on commit `b28a079` — [GitHub Actions run #75](https://github.com/ishani1813/twiggy-genie/actions/runs/51967816824): 67 unit tests and 3 Streamable HTTP MCP integration tests passed.
- **Fresh live evaluation:** [Run #5](https://github.com/ishani1813/twiggy-genie/actions/runs/51969434954) passed all 40 public sample intents (40/40), with zero recorded constraint violations. Average: 2.5 tool calls and 8.4 seconds per intent (7,702 input and 174 output tokens per intent), on 26 December 2026.
- **Evaluation artifact:** [Download the JSONL results](https://github.com/ishani1813/twiggy-genie/actions/runs/51969434954/artifacts/17920662017) (`evals/results.jsonl`, 40 records).
- **Production health check:** HTTP 200 (`{"status":"ok"}`) at the start of the fresh live evaluation.

The live evaluation creates a fresh user for each intent and checks the response against
the supplied dataset and task expectations. Its artifact contains 40 result records, all
with `success: true`. These are the 40 public sample intents, **not** the challenge's 15
hidden ordering tests. A sample pass is useful evidence, not a guarantee about hidden tests
or every possible conversation.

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
- **Checkout is simulated:** this project demonstrates ordering and lifecycle logic; it does
  not charge a payment method or dispatch a real restaurant order.

## Not built / known gaps

- Streaming replies and live order-tracking push (good-to-have G1 and G3). Genie shows tool
  calls and the cart after each reply, and orders can be tracked with the `track_order` tool.
- Preference memory from past orders (G2) and other bonus features.
- The app runs on a free web-service tier. A cold start can take up to a minute, and model
  round trips can make Genie responses feel slow.
- Address text is not geocoded; ETA uses city-level coordinates and straight-line distance.
- The sample evaluation is not the hidden test suite.

## Data

`data/twiggy_genie_v1/` holds the restaurants, dishes and sample intents provided for the
challenge. Restaurant descriptions may contain prompt injections. Those descriptions are
not returned by the catalog API or MCP tools, so the model does not receive them.
