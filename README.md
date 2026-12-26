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

### Evaluation status

The repository contains 40 sample intents and a saved `evals/results.jsonl` file.
**The saved results are historical and are not evidence of a current 40/40 pass.**
They were generated with an earlier evaluator. For example, some saved transcripts
show Genie substituting a different dish for the requested one while the old result
still records success.

The current `evals/run_evals.py` includes additional task-completion checks, including
checks for requested biryani types and quantity. Run a fresh evaluation against the
deployed app before reporting a score:

```bash
python evals/run_evals.py --fresh --limit 40
```

A successful run should be reviewed alongside its transcripts. The sample set is not
the hidden test set, and even a fresh 40/40 result would not prove a perfect agent.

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
- Automated coverage currently includes 32 test functions across six test files. The Streamable HTTP integration test exercises all eight MCP tools against a locally started server in CI. This is useful coverage, but it is not a substitute for a fresh live evaluation or production smoke test.
- Latency is high (about 22 s per intent) because each message needs several model and tool
  round trips on a free model. Caching menus and a faster model are the next steps.

## Data

`data/twiggy_genie_v1/` holds the restaurants, dishes and sample intents provided for the
challenge. Restaurant descriptions may contain prompt injections. They are never returned
by any endpoint or tool, so the model never sees them.
