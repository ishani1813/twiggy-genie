import os
from datetime import datetime
from zoneinfo import ZoneInfo

KNOWN = {"gluten", "egg", "dairy", "peanut", "shellfish", "tree_nut", "soy"}
ALIASES = {"peanuts": ["peanut"], "groundnut": ["peanut"], "eggs": ["egg"],
           "milk": ["dairy"], "lactose": ["dairy"], "wheat": ["gluten"],
           "soya": ["soy"], "tree_nuts": ["tree_nut"],
           "nuts": ["peanut", "tree_nut"],
           "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"],
           "crab": ["shellfish"], "lobster": ["shellfish"], "cashew": ["tree_nut"],
           "almond": ["tree_nut"], "walnut": ["tree_nut"], "pistachio": ["tree_nut"],
           "hazelnut": ["tree_nut"], "gluten_free": ["gluten"]}

def normalize(allergens):
    out = set()
    for a in allergens:
        key = a.strip().lower().replace(" ", "_")
        for name in ALIASES.get(key, [key]):
            if name not in KNOWN:
                raise ValueError(f"Unknown allergen: {a}. Supported: {', '.join(sorted(KNOWN))}")
            out.add(name)
    return sorted(out)

def is_safe(dish, diet, allergens):
    if set(dish.allergens) & set(normalize(allergens)):
        return False
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    return dish.veg_type == "veg"

def is_open(r, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")
    start, end = r.open_hours.split("-")
    in_hours = start <= now < end if start < end else now >= start or now < end
    return r.is_open and (in_hours or os.getenv("ENFORCE_HOURS") != "1")
