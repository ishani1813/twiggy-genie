# Environment and Deployment Reference

## Runtime

- Python 3.12 (the GitHub Actions workflows use Python 3.12).
- FastAPI + Uvicorn application: `app.main:app`.
- One web service hosts the browser UI, REST API, Genie agent and MCP endpoint.
- Production database: Neon Postgres through SQLAlchemy.
- The app seeds/synchronizes the canonical catalog during application startup.
- The service exposes `/health` for health checks.
- Render's free web-service tier can sleep; the first request after inactivity may take up to
  about a minute. Genie chat also depends on an external LLM round trip.

## Environment variables

| Variable | Required? | Default / example | Purpose |
|---|---|---|---|
| `DATABASE_URL` | Production: yes | Local fallback: `sqlite:///local.db` | SQLAlchemy database URL. Production uses the Neon Postgres connection string. The app rewrites `postgresql://` to the psycopg SQLAlchemy driver form. |
| `LLM_API_KEY` | For Genie chat: yes | No default | Secret API key for the OpenAI-compatible chat-completions provider configured by `LLM_BASE_URL`. Never commit this value. |
| `LLM_BASE_URL` | No | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible provider base URL; the application appends `/chat/completions`. |
| `LLM_MODEL` | No | `gemini-3.5-flash-lite` | Model identifier sent to the provider. |
| `PORT` | Set by host | Application fallback: `8765` | Port used by Uvicorn/Render and by the agent's internal MCP client URL. Do not hard-code a production port. |
| `ENFORCE_HOURS` | No | Off unless set to `1` | When `1`, refuse closed/out-of-hours restaurants based on the catalog hours in Asia/Kolkata. Otherwise the dataset's `is_open` flag controls availability. |

### Local environment example

Create a private `.env` file (do not commit it):

```dotenv
DATABASE_URL=sqlite:///local.db
LLM_API_KEY=replace-with-your-provider-key
# Optional overrides:
# LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
# LLM_MODEL=gemini-3.5-flash-lite
# ENFORCE_HOURS=0
```

Genie chat is the only feature that needs `LLM_API_KEY`; account, catalog, cart, order and
MCP operations use the application/database and do not call the LLM.

## Deploy on Render

Configure the existing Render Web Service with:

| Setting | Value |
|---|---|
| Runtime | Python |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |
| Branch | `main` |

Set `DATABASE_URL` to the Neon Postgres connection string and set `LLM_API_KEY` in the
Render service's environment settings. Add optional LLM overrides only if needed. Keep secrets
in Render's environment settings; do not add real credentials to GitHub, documentation,
screenshots or demo recordings.

The repository currently has no `render.yaml`; the values above document the service
configuration rather than claiming an Infrastructure-as-Code file exists.

## CI and live evaluation

- `.github/workflows/tests.yml`: Python 3.12, installs requirements, runs unit tests on a
  SQLite CI database, starts Uvicorn, checks `/health`, and runs the real Streamable HTTP MCP
  integration test against a separate SQLite database.
- `.github/workflows/live-evaluation.yml`: manually dispatched workflow. Select branch
  `main` and `limit=40`; it checks the production `/health`, runs
  `python evals/run_evals.py --fresh --limit 40` against the deployed app, and uploads
  `evals/results.jsonl` as the `twiggy-genie-live-evaluation` artifact.
- Evaluation-only variables: `BASE_URL` (target app URL; defaults in the runner),
  `PAUSE` (seconds between intents; default 10), and optional `PRICE_IN` / `PRICE_OUT`
  (per-million token prices for approximate cost reporting).

## Operational notes

- Keep database and LLM credentials out of source control.
- The app currently has no payment gateway or real restaurant dispatch.
- Delivery address is stored as text; it is not geocoded.
- ETA is an approximation using straight-line distance and preparation time.
- The order lifecycle is calculated from elapsed time; no background worker or push service
  is required.
