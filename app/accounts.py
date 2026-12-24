import secrets
from fastapi import APIRouter, Depends, HTTPException
from pwdlib import PasswordHash
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from app.auth import Profile, current_user, digest
from app.db import Base, SessionLocal
from app.models import Restaurant, User

router = APIRouter(prefix="/api")
hasher = PasswordHash.recommended()  # Argon2

class Address(Base):
    __tablename__ = "addresses"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    line: Mapped[str]

class FullProfile(Profile):
    address: str = Field(min_length=5, max_length=200)

class AddressUpdate(BaseModel):
    address: str = Field(min_length=5, max_length=300)

class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    password: str = Field(min_length=8, max_length=100)

class Signup(Credentials, FullProfile):
    pass

def location(s, city):
    # No geocoder: the address is placed at the middle of the city's restaurants.
    lat, lng = s.execute(select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
                         .where(Restaurant.city == city)).one()
    if lat is None:
        raise HTTPException(422, "Unknown city")
    return lat, lng

def new_token(user):
    token = secrets.token_urlsafe(32)
    user.token_hash = digest(token)
    return token

@router.post("/signup")
def signup(body: Signup):
    with SessionLocal() as s:
        lat, lng = location(s, body.city)
        user = User(email=body.email.lower(), password_hash=hasher.hash(body.password),
                    lat=lat, lng=lng, **body.model_dump(include=set(Profile.model_fields)))
        token = new_token(user)
        s.add(user)
        try:
            s.flush()
        except IntegrityError:
            raise HTTPException(409, "Email already registered")
        s.add(Address(user_id=user.id, line=body.address))
        s.commit()
    return {"token": token}

@router.post("/login")
def login(body: Credentials):
    with SessionLocal() as s:
        user = s.scalar(select(User).where(User.email == body.email.lower()))
        if not user or not hasher.verify(body.password, user.password_hash):
            raise HTTPException(401, "Wrong email or password")
        token = new_token(user)  # a new login replaces the old token
        s.commit()
    return {"token": token}

@router.get("/address")
def get_address(current=Depends(current_user)):
    with SessionLocal() as s:
        address = s.get(Address, current.id)
        return {"address": address.line if address else ""}

@router.put("/address")
def save_address(body: AddressUpdate, current=Depends(current_user)):
    with SessionLocal() as s:
        address = s.get(Address, current.id)
        if address:
            address.line = body.address.strip()
        else:
            s.add(Address(user_id=current.id, line=body.address.strip()))
        s.commit()
    return {"saved": True, "address": body.address.strip()}

@router.put("/profile")
def update_profile(body: FullProfile, current=Depends(current_user)):
    with SessionLocal() as s:
        user = s.get(User, current.id)
        user.lat, user.lng = location(s, body.city)
        for key, value in body.model_dump(include=set(Profile.model_fields)).items():
            setattr(user, key, value)
        s.merge(Address(user_id=user.id, line=body.address))
        s.commit()
    return {"saved": True}
