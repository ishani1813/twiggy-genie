import os
from datetime import datetime
from zoneinfo import ZoneInfo

KNOWN = {"gluten", "egg", "dairy", "peanut", "shellfish", "tree_nut", "soy"}
ALIASES = {
    "peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"],
    "eggs": ["egg"], "albumen": ["egg"],
    "milk": ["dairy"], "lactose": ["dairy"], "butter": ["dairy"],
    "cheese": ["dairy"], "cream": ["dairy"], "whey": ["dairy"], "casein": ["dairy"],
    "wheat": ["gluten"], "barley": ["gluten"], "rye": ["gluten"],
    "soya": ["soy"], "soybean": ["soy"], "soybeans": ["soy"],
    "tree_nuts": ["tree_nut"], "tree_nut": ["tree_nut"],
    "nuts": ["peanut", "tree_nut"],
    "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"],
    "crab": ["shellfish"], "lobster": ["shellfish"], "clam": ["shellfish"],
    "mussel": ["shellfish"], "oyster": ["shellfish"],
    "cashew": ["tree_nut"], "almond": ["tree_nut"], "walnut": ["tree_nut"],
    "pistachio": ["tree_nut"], "hazelnut": ["tree_nut"], "pecan": ["tree_nut"],
    "gluten_free": ["gluten"],
}

def normalize(allergens):
    out = set()
    for allergen in allergens or []:
        key = str(allergen).strip().lower().replace("-", "_").replace(" ", "_")
        if not key:
            continue
        names = ALIASES.get(key, [key])
        for name in names:
            if name not in KNOWN:
                raise ValueError(
                    f"Unknown allergen: {allergen}. Supported: {', '.join(sorted(KNOWN))}"
                )
            out.add(name)
    return sorted(out)

def is_safe(dish, diet, allergens):
    # Normalize both sides: catalog metadata is not guaranteed to use canonical labels.
    try:
        dish_allergens = set(normalize(dish.allergens))
    except ValueError:
        # Unknown catalog allergen metadata must hide the dish, never crash search
        # or accidentally make an unsafe dish appear safe.
        return False
    user_allergens = set(normalize(allergens))
    if dish_allergens & user_allergens:
        return False

    diet_key = str(diet or "veg").strip().lower().replace("-", "").replace("_", "")
    veg_type = str(dish.veg_type or "").strip().lower().replace("-", "").replace("_", "")
    if diet_key in {"nonveg", "nonvegetarian"}:
        return True
    if diet_key in {"eggetarian", "egg"}:
        return veg_type in {"veg", "vegetarian", "egg", "eggetarian"}
    if diet_key == "jain":
        return veg_type in {"veg", "vegetarian"} and bool(dish.jain_friendly)
    # Default conservatively to vegetarian for unknown/empty diet values.
    return veg_type in {"veg", "vegetarian"}

def is_open(r, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")
    start, end = r.open_hours.split("-")
    in_hours = start <= now < end if start < end else now >= start or now < end
    return r.is_open and (in_hours or os.getenv("ENFORCE_HOURS") != "1")
