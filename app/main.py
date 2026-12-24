from contextlib import asynccontextmanager
from fastapi.staticfiles import StaticFiles
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from app.accounts import router as accounts_router
from app.agent import router as agent_router
from app.auth import current_user, router
from app.catalog import router as catalog_router
from app.db import Base, engine
from app.mcp_server import mcp, mcp_app
from app.orders import router as orders_router
from app.seed import seed_database

Base.metadata.create_all(engine)
# Lightweight additive migration for existing deployments.
if "delivery_address" not in {c["name"] for c in inspect(engine).get_columns("orders")}:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE orders ADD COLUMN delivery_address VARCHAR(300)"))

@asynccontextmanager
async def lifespan(app):
    # Sync canonical JSON data on every deployment/startup; upsert preserves user data.
    seed_database()
    async with mcp.session_manager.run():
        yield

app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
for r in (router, catalog_router, orders_router, agent_router, accounts_router):
    app.include_router(r)

@app.exception_handler(ValueError)
def bad_request(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return {"diet": user.diet, "allergens": user.allergens,
            "city": user.city, "budget": user.budget}

app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.mount("/", mcp_app)  # keep last: serves /mcp
