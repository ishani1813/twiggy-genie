import os
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import time
import pytest

from app.db import Base, SessionLocal, engine
from app.models import CartItem, Dish, Order, Restaurant, User
from app.accounts import Address
from app import orders


@pytest.fixture(autouse=True)
def create_tables():
    Base.metadata.create_all(engine)


def make_customer(prefix):
    """Create an isolated customer, restaurant, dish and saved delivery address."""
    with SessionLocal(expire_on_commit=False) as s:
        user = User(
            diet="veg", allergens=[], city="X", lat=0, lng=0, budget=500
        )
        restaurant = Restaurant(
            id=f"{prefix}-R", name=f"{prefix} Kitchen", city="X",
            cuisine="Indian", description="", lat=0, lng=0, rating=4.5,
            open_hours="00:00-24:00", is_open=True, price_band=1,
        )
        dish = Dish(
            id=f"{prefix}-D", restaurant_id=restaurant.id, name=f"{prefix} Dish",
            veg_type="veg", jain_friendly=True, spice_level=1, allergens=[],
            price=100, prep_minutes=10, rating=4.5,
        )
        s.add_all([user, restaurant, dish])
        s.flush()
        s.add(Address(user_id=user.id, line=f"{prefix} Test Address, Pune"))
        s.commit()
        return user, dish.id


def test_confirmation_is_required_single_use_and_cart_is_cleared():
    user, dish_id = make_customer("CONFIRM")
    orders.add_to_cart(user, dish_id)

    with pytest.raises(ValueError, match="Invalid or expired"):
        orders.place_order(user, "made-up")

    confirmation_id = orders.preview_order(user)["confirmation_id"]
    placed = orders.place_order(user, confirmation_id)
    assert placed["status"] == "PLACED"
    assert placed["delivery_address"] == "CONFIRM Test Address, Pune"
    assert orders.view_cart(user)["items"] == []

    with pytest.raises(ValueError, match="Invalid or expired"):
        orders.place_order(user, confirmation_id)


def test_cart_change_invalidates_previous_confirmation():
    user, dish_id = make_customer("FINGERPRINT")
    orders.add_to_cart(user, dish_id)
    confirmation_id = orders.preview_order(user)["confirmation_id"]

    orders.add_to_cart(user, dish_id, 1)
    with pytest.raises(ValueError, match="Cart changed"):
        orders.place_order(user, confirmation_id)


def test_cart_and_order_data_are_isolated_per_user():
    first, dish_id = make_customer("OWNER")
    second, _ = make_customer("OTHER")

    orders.add_to_cart(first, dish_id, 2)
    assert orders.view_cart(first)["items"][0]["quantity"] == 2
    assert orders.view_cart(second)["items"] == []

    confirmation_id = orders.preview_order(first)["confirmation_id"]
    placed = orders.place_order(first, confirmation_id)

    assert len(orders.list_orders(first)) == 1
    assert orders.list_orders(second) == []
    with pytest.raises(ValueError, match="Order not found"):
        orders.track_order(second, placed["order_id"])
    with pytest.raises(ValueError, match="Order not found"):
        orders.cancel_order(second, placed["order_id"])


def test_order_cancellation_is_allowed_before_preparation_only():
    user, dish_id = make_customer("CANCEL")
    orders.add_to_cart(user, dish_id)
    confirmation_id = orders.preview_order(user)["confirmation_id"]
    placed = orders.place_order(user, confirmation_id)

    cancelled = orders.cancel_order(user, placed["order_id"])
    assert cancelled["status"] == "CANCELLED"

    # A separate order aged beyond the three-minute acceptance window is preparing.
    user2, dish_id2 = make_customer("TOOLATE")
    orders.add_to_cart(user2, dish_id2)
    confirmation_id2 = orders.preview_order(user2)["confirmation_id"]
    placed2 = orders.place_order(user2, confirmation_id2)
    with SessionLocal(expire_on_commit=False) as s:
        order = s.get(Order, placed2["order_id"])
        order.created_at = time.time() - (4 * 60)
        s.commit()

    with pytest.raises(ValueError, match="Too late to cancel"):
        orders.cancel_order(user2, placed2["order_id"])


def test_delivery_address_is_saved_as_an_order_snapshot():
    user, dish_id = make_customer("ADDRESS")
    orders.add_to_cart(user, dish_id)
    confirmation_id = orders.preview_order(user)["confirmation_id"]
    placed = orders.place_order(user, confirmation_id)

    with SessionLocal(expire_on_commit=False) as s:
        address = s.get(Address, user.id)
        address.line = "A different address, Pune"
        s.commit()

    tracked = orders.track_order(user, placed["order_id"])
    assert tracked["delivery_address"] == "ADDRESS Test Address, Pune"



def test_missing_address_does_not_consume_confirmation():
    user, dish_id = make_customer("NOADDRESS")
    with SessionLocal(expire_on_commit=False) as s:
        s.delete(s.get(Address, user.id))
        s.commit()

    orders.add_to_cart(user, dish_id)
    confirmation_id = orders.preview_order(user)["confirmation_id"]
    with pytest.raises(ValueError, match="delivery address"):
        orders.place_order(user, confirmation_id)

    # The failed attempt must roll back the confirmation claim.
    with SessionLocal() as s:
        s.add(Address(user_id=user.id, line="Added later, Pune"))
        s.commit()
    placed = orders.place_order(user, confirmation_id)
    assert placed["delivery_address"] == "Added later, Pune"


def test_confirmation_cannot_be_used_by_another_user():
    first, dish_id = make_customer("TOKENOWNER")
    second, _ = make_customer("TOKENOTHER")
    orders.add_to_cart(first, dish_id)
    confirmation_id = orders.preview_order(first)["confirmation_id"]

    with pytest.raises(ValueError, match="Invalid or expired"):
        orders.place_order(second, confirmation_id)
    assert orders.view_cart(first)["items"][0]["quantity"] == 1


def test_cart_quantity_endpoint_updates_and_removes_items():
    user, dish_id = make_customer("QUANTITY")
    orders.add_to_cart(user, dish_id)

    updated = orders.set_cart_quantity_route(
        dish_id, orders.QuantityUpdate(quantity=3), user
    )
    assert updated["items"][0]["quantity"] == 3

    decreased = orders.set_cart_quantity_route(
        dish_id, orders.QuantityUpdate(quantity=2), user
    )
    assert decreased["items"][0]["quantity"] == 2

    removed = orders.remove_cart_item_route(dish_id, user)
    assert removed["items"] == []


def test_cart_quantity_rejects_negative_and_excessive_values():
    with pytest.raises(Exception):
        orders.QuantityUpdate(quantity=-1)
    with pytest.raises(Exception):
        orders.QuantityUpdate(quantity=21)
