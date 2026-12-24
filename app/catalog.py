import re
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
           max_eta: int | None = None, user=Depends(current_user),
           dish: str | None = None, min_spice: int = 0, limit: int = 10):
    q = select(Restaurant).where(Restaurant.city == user.city,
                                 Restaurant.rating >= min_rating)
    if cuisine:
        q = q.where(Restaurant.cuisine.ilike(cuisine))
    results = []
    with SessionLocal() as s:
        for r in s.scalars(q).all():
            if not is_open(r):
                continue
            diet = "veg" if veg_only and user.diet != "jain" else user.diet
            travel = travel_minutes(user, r)
            words = (dish or "").lower().split()
            found = [d for d in s.scalars(select(Dish).where(Dish.restaurant_id == r.id))
                     if is_safe(d, diet, user.allergens)
                     and (max_price is None or d.price <= max_price)
                     and (max_eta is None or d.prep_minutes + travel <= max_eta)
                     and d.spice_level >= min_spice
                     and all(w in (d.name + " " + r.cuisine).lower() for w in words)]
            if found:
                best, seen = [], set()
                for d in sorted(found, key=lambda d: (-d.rating, d.price)):
                    base = re.sub(r"\s*\(.*\)", "", d.name).strip().lower()
                    if base not in seen:
                        seen.add(base)
                        best.append(d)
                    if len(best) == 3:
                        break
                results.append({"id": r.id, "name": r.name, "cuisine": r.cuisine,
                    "rating": r.rating, "lat": r.lat, "lng": r.lng,
                    "eta_minutes": min(d.prep_minutes for d in found) + travel,
                    "matches": [{"id": d.id, "name": d.name, "price": d.price,
                                 "spice_level": d.spice_level, "allergens": d.allergens, "veg_type": d.veg_type,
                                 "eta_minutes": d.prep_minutes + travel} for d in best]
                               if words or min_spice or max_price else []})
    return sorted(results, key=lambda x: -x["rating"])[:min(max(limit, 1), 50)]

@router.get("/restaurants/{rid}/menu")
def menu(rid: str, user=Depends(current_user)):
    with SessionLocal() as s:
        r = s.get(Restaurant, rid)
        if not r or r.city != user.city:
            raise HTTPException(404, "Restaurant not found")
        dishes = s.scalars(select(Dish).where(Dish.restaurant_id == rid)).all()
        return {"id": r.id, "restaurant": r.name, "cuisine": r.cuisine, "rating": r.rating,
                "lat": r.lat, "lng": r.lng, "open": is_open(r), "dishes": [
            {"id": d.id, "name": d.name, "price": d.price,
             "spice_level": d.spice_level, "allergens": d.allergens, "veg_type": d.veg_type,
             "eta_minutes": d.prep_minutes + travel_minutes(user, r)}
            for d in dishes if is_safe(d, user.diet, user.allergens)]}
