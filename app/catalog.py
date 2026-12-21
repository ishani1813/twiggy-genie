from math import asin, cos, radians, sin, sqrt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import current_user
from app.db import SessionLocal
from app.models import Dish, Restaurant
from app.safety import is_open, is_safe

router = APIRouter(prefix="/api")

def travel_minutes(u, r):
    a = (sin(radians(r.lat - u.lat) / 2) ** 2 + cos(radians(u.lat))
         * cos(radians(r.lat)) * sin(radians(r.lng - u.lng) / 2) ** 2)
    return round(2 * 6371 * asin(sqrt(a)) * 3)  # 3 min per km

@router.get("/restaurants")
def search(cuisine: str | None = None, veg_only: bool = False,
           max_price: float | None = None, min_rating: float = 0,
           max_eta: int | None = None, user=Depends(current_user)):
    q = select(Restaurant).where(Restaurant.city == user.city,
                                 Restaurant.rating >= min_rating)
    if cuisine:
        q = q.where(Restaurant.cuisine.ilike(cuisine))
    results = []
    with SessionLocal() as s:
        for r in s.scalars(q).all():
            if not is_open(r):
                continue
            dishes = s.scalars(select(Dish).where(Dish.restaurant_id == r.id))
            etas = [d.prep_minutes + travel_minutes(user, r) for d in dishes
                    if is_safe(d, "veg" if veg_only and user.diet != "jain" else user.diet, user.allergens)
                    and (max_price is None or d.price <= max_price)]
            if etas and (max_eta is None or min(etas) <= max_eta):
                results.append({"id": r.id, "name": r.name, "cuisine": r.cuisine,
                                "rating": r.rating, "eta_minutes": min(etas)})
    return sorted(results, key=lambda x: -x["rating"])[:10]

@router.get("/restaurants/{rid}/menu")
def menu(rid: str, user=Depends(current_user)):
    with SessionLocal() as s:
        r = s.get(Restaurant, rid)
        if not r or r.city != user.city:
            raise HTTPException(404, "Restaurant not found")
        dishes = s.scalars(select(Dish).where(Dish.restaurant_id == rid)).all()
        return {"restaurant": r.name, "open": is_open(r), "dishes": [
            {"id": d.id, "name": d.name, "price": d.price,
             "spice_level": d.spice_level, "allergens": d.allergens,
             "eta_minutes": d.prep_minutes + travel_minutes(user, r)}
            for d in dishes if is_safe(d, user.diet, user.allergens)]}
