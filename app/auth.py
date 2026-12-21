import hashlib, secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from app.db import SessionLocal
from app.models import Restaurant, User
from app.safety import normalize

router = APIRouter()
bearer = HTTPBearer()

class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = Field(gt=0)

    @field_validator("allergens")
    @classmethod
    def clean(cls, v):
        return normalize(v)

def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

@router.post("/api/eval/token")
def eval_token(p: Profile):
    with SessionLocal() as s:
        lat, lng = s.execute(
            select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
            .where(Restaurant.city == p.city)
        ).one()
        if lat is None:
            raise HTTPException(422, "Unknown city")
        token = secrets.token_urlsafe(32)
        s.add(User(**p.model_dump(), lat=lat, lng=lng, token_hash=digest(token)))
        s.commit()
    return {"token": token}

def current_user(c: HTTPAuthorizationCredentials = Depends(bearer)) -> User:
    with SessionLocal() as s:
        user = s.scalar(select(User).where(User.token_hash == digest(c.credentials)))
    if not user:
        raise HTTPException(401, "Invalid token")
    return user
