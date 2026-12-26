from types import SimpleNamespace as NS
from app.safety import is_safe

def test_plural_allergen_still_blocks():
    dish = NS(allergens=["peanut"], veg_type="veg", jain_friendly=True)
    assert not is_safe(dish, "veg", ["peanuts"])

from app.catalog import dish_query_matches


def test_dessert_category_matches_real_dataset_dish_names():
    assert dish_query_matches("Gulab Jamun (Regular)", "North Indian", "in dessert")
    assert dish_query_matches("Rasmalai", "North Indian", "dessert")
    assert dish_query_matches("Chocolate Brownie (Large)", "Desserts", "dessert")


def test_dessert_category_does_not_match_savoury_dishes():
    assert not dish_query_matches("Chettinad Chicken", "South Indian", "dessert")


def test_direct_dish_search_still_works():
    assert dish_query_matches("Mysore Masala Dosa", "South Indian", "masala dosa")



def test_unknown_catalog_allergen_fails_closed():
    dish = NS(allergens=["mystery ingredient"], veg_type="veg", jain_friendly=True)
    assert not is_safe(dish, "veg", [])
