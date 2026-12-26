import re
from math import asin, cos, radians, sin, sqrt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import current_user
from app.db import SessionLocal
from app.models import Dish, Restaurant
from app.safety import is_open, is_safe

router = APIRouter(prefix="/api")

# Natural-language category matching: the data stores individual dish names,
# such as "Rasmalai", rather than a literal "Dessert" category.
_CATEGORY_PATTERNS = {
    "chaat": re.compile(
        r"chaat|pani\s*puri|golgappa|gol\s*gappa|bhel\s*puri|"
        r"aloo\s*tikki|dahi\s*puri|sev\s*puri|raj\s*kachori|"
        r"samosa\s*chaat|dahi\s*bhalla|corn\s*chaat", re.I
    ),
    "crunchy": re.compile(
        r"chaat|puri|kachori|tikki|vada|pakora|pakoda|samosa|papad|"
        r"nachos|fries|chips|crispy|crunch|bhel|sev|dabeli", re.I
    ),
    "dessert": re.compile(
        r"gulab|jamun|rasmalai|kheer|halwa|laddu|jalebi|chikki|"
        r"cake|ice\s*cream|mousse|tart|pastry|brownie|pudding|"
        r"sundae|cheesecake|pavlova|meringue|dessert|kulfi|barfi|"
        r"payasam|mishti|sweet", re.I
    ),
}
_CATEGORY_ALIASES = {"desserts": "dessert", "sweet": "dessert", "sweets": "dessert", "chaats": "chaat", "crispy": "crunchy", "crunchies": "crunchy"}
_QUERY_STOP_WORDS = {
    "in", "a", "an", "the", "for", "of", "some", "any", "please", "show", "me",
    "under", "below", "less", "than", "upto", "up", "to", "rs", "rupee", "rupees",
    "something", "spicy", "snack", "snacks", "food", "foods", "dish", "dishes",
    "item", "items", "available", "find", "showing", "options", "option", "please",
}

def dish_query_matches(name: str, cuisine: str, query: str | None) -> bool:
    """Match dish names, cuisine words, and common natural-language categories."""
    words = [w for w in re.findall(r"[a-z]+", (query or "").lower())
             if w not in _QUERY_STOP_WORDS]
    words = [_CATEGORY_ALIASES.get(word, word) for word in words]
    if not words:
        return True
    # If every meaningful query word is part of the dish name, interpret a
    # multiword phrase as an exact dish request (allowing parenthetical size
    # variants), not as a substring that can silently match a different dish.
    base_name = re.sub(r"\\s*\\([^)]*\\)", "", name).strip()
    name_words = re.findall(r"[a-z]+", base_name.lower())
    if len(words) >= 2 and all(word in name_words for word in words):
        # Permit a descriptive prefix (e.g. "Mysore Masala Dosa" for
        # "masala dosa"), but never a trailing modifier that changes the dish
        # (e.g. "Paneer Tikka Masala" for "paneer tikka").
        return name_words[-len(words):] == words

    text = f"{name} {cuisine}".lower()
    for category, pattern in _CATEGORY_PATTERNS.items():
        if category in words:
            if not pattern.search(name):
                return False
            words.remove(category)
    return all(word in text for word in words)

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
            found = [d for d in s.scalars(select(Dish).where(Dish.restaurant_id == r.id))
                     if is_safe(d, diet, user.allergens)
                     and (max_price is None or d.price <= max_price)
                     and (max_eta is None or d.prep_minutes + travel <= max_eta)
                     and d.spice_level >= min_spice
                     and dish_query_matches(d.name, r.cuisine, dish)]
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
                               })
    return sorted(results, key=lambda x: -x["rating"])[:min(max(limit, 1), 50)]

@router.get("/restaurants/{rid}/menu")
def menu(rid: str, user=Depends(current_user)):
    with SessionLocal() as s:
        r = s.get(Restaurant, rid)
        if not r or r.city != user.city:
            raise HTTPException(404, "Restaurant not found")
        dishes = s.scalars(select(Dish).where(Dish.restaurant_id == rid)).all()

        # Generated catalog data can contain repeated rows for the same named dish.
        # Keep distinct named variants (for example Regular, Large and Combo), but
        # show only one row for an identical dish name. Prefer the highest-rated
        # record, then the lower price, so the displayed option is deterministic.
        unique_dishes = {}
        for d in dishes:
            if not is_safe(d, user.diet, user.allergens):
                continue
            key = re.sub(r"\\s+", " ", d.name).strip().casefold()
            current = unique_dishes.get(key)
            if current is None or (-d.rating, d.price, d.prep_minutes, d.id) < (
                -current.rating, current.price, current.prep_minutes, current.id
            ):
                unique_dishes[key] = d

        return {"id": r.id, "restaurant": r.name, "cuisine": r.cuisine, "rating": r.rating,
                "lat": r.lat, "lng": r.lng, "open": is_open(r), "dishes": [
            {"id": d.id, "name": d.name, "price": d.price,
             "spice_level": d.spice_level, "allergens": d.allergens, "veg_type": d.veg_type,
             "eta_minutes": d.prep_minutes + travel_minutes(user, r)}
            for d in unique_dishes.values()]}
