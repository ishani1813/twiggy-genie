from fastapi import Depends, FastAPI
from app.auth import current_user, router
from app.catalog import router as catalog_router
from app.db import Base, engine

Base.metadata.create_all(engine)
app = FastAPI(title="Twiggy Commerce API")
app.include_router(router)
app.include_router(catalog_router)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return {"diet": user.diet, "allergens": user.allergens,
            "city": user.city, "budget": user.budget}
