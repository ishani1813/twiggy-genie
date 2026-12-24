import os
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from types import SimpleNamespace

from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant
from app.catalog import dish_query_matches, search


def test_dessert_plural_and_price_language_match():
    assert dish_query_matches("Rasmalai", "North Indian", "desserts under ₹200")
    assert dish_query_matches("Gulab Jamun", "North Indian", "dessert")
    assert not dish_query_matches("Chicken Biryani", "North Indian", "desserts")


def test_search_returns_filtered_dish_matches_without_error():
    Base.metadata.create_all(engine)
    user = SimpleNamespace(
        city="Kolkata", lat=22.57, lng=88.36, diet="veg", allergens=[]
    )
    with SessionLocal() as session:
        session.add(Restaurant(
            id="SEARCH-R1", name="Sweet Kitchen", city="Kolkata",
            cuisine="North Indian", description="", lat=22.57, lng=88.36,
            rating=4.5, open_hours="00:00-24:00", is_open=True, price_band=1,
        ))
        session.add(Dish(
            id="SEARCH-D1", restaurant_id="SEARCH-R1", name="Rasmalai",
            veg_type="veg", jain_friendly=True, spice_level=0, allergens=[],
            price=150, prep_minutes=10, rating=4.8,
        ))
        session.commit()

    results = search(user=user, dish="desserts under ₹200", max_price=200)
    assert len(results) == 1
    assert results[0]["matches"][0]["name"] == "Rasmalai"
    assert results[0]["matches"][0]["price"] == 150


def test_chaat_and_crunchy_category_matching():
    assert dish_query_matches("Papdi Chaat", "South Indian", "papdi chaat")
    assert dish_query_matches("Bhel Puri", "Street Food", "something crunchy")
    assert dish_query_matches("Aloo Tikki Chaat", "Street Food", "crunchy snacks")
    assert not dish_query_matches("Chicken Biryani", "North Indian", "something crunchy")


def test_canonical_dataset_contains_new_chaat_varieties():
    import json
    from pathlib import Path

    data = json.loads(
        (Path(__file__).parents[1] / "data/twiggy_genie_v1/dishes.json")
        .read_text(encoding="utf-8")
    )
    names = {dish["name"] for dish in data}
    assert {
        "Papdi Chaat", "Aloo Tikki Chaat", "Dahi Puri", "Sev Puri",
        "Raj Kachori", "Samosa Chaat", "Dahi Bhalla", "Corn Chaat",
    } <= names
    assert len(data) == 3000


def test_hyderabad_has_real_dessert_menu_and_search_matches():
    import json
    from pathlib import Path

    root = Path(__file__).parents[1] / "data/twiggy_genie_v1"
    restaurants = {r["id"]: r for r in json.loads((root / "restaurants.json").read_text())}
    dishes = json.loads((root / "dishes.json").read_text())
    sweet = restaurants["R040"]
    assert sweet["city"] == "Hyderabad"
    assert sweet["cuisine"] == "Desserts"
    menu = [d for d in dishes if d["restaurant_id"] == "R040"]
    assert len(menu) == 25
    assert any(d["name"] in {"Rasmalai", "Gulab Jamun", "Fruit Custard", "Chocolate Brownie"} and d["price"] <= 200 for d in menu)
    assert all(len([d for d in dishes if d["restaurant_id"] == r["id"]]) == 25 for r in restaurants.values())

