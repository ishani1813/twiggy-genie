import os
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
import pytest
from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant, User
from app import orders

def test_confirmation_is_required_and_single_use():
    Base.metadata.create_all(engine)
    with SessionLocal(expire_on_commit=False) as s:
        user = User(diet="veg", allergens=[], city="X", lat=0, lng=0, budget=500)
        s.add_all([user, Restaurant(id="R1", name="r", city="X", cuisine="c",
            description="", lat=0, lng=0, rating=4, open_hours="00:00-24:00",
            is_open=True, price_band=1), Dish(id="D1", restaurant_id="R1", name="d",
            veg_type="veg", jain_friendly=True, spice_level=1, allergens=[],
            price=100, prep_minutes=10, rating=4)])
        s.commit()
    orders.add_to_cart(user, "D1")
    with pytest.raises(ValueError):
        orders.place_order(user, "made-up")
    cid = orders.preview_order(user)["confirmation_id"]
    assert orders.place_order(user, cid)["status"] == "PLACED"
    with pytest.raises(ValueError):
        orders.place_order(user, cid)
