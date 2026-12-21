from types import SimpleNamespace as NS
from app.safety import is_safe

def test_plural_allergen_still_blocks():
    dish = NS(allergens=["peanut"], veg_type="veg", jain_friendly=True)
    assert not is_safe(dish, "veg", ["peanuts"])
