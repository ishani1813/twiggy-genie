import hashlib, json, secrets, time
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from app.auth import current_user
from app.catalog import travel_minutes
from app.db import SessionLocal
from app.models import CartItem, Confirmation, Dish, Order, Restaurant
from app.accounts import Address
from app.safety import is_open, is_safe

router = APIRouter(prefix="/api")

def check(user, dish, r):
    if r.city != user.city:
        raise ValueError("Restaurant is not in your city")
    if not is_open(r):
        raise ValueError("Restaurant is closed")
    if not is_safe(dish, user.diet, user.allergens):
        raise ValueError(f"{dish.name} breaks your diet or allergen rules")

def summary(s, user):
    rows = s.scalars(select(CartItem).where(CartItem.user_id == user.id)
                     .order_by(CartItem.dish_id)).all()
    items, total, eta, rid = [], 0, 0, None
    for row in rows:
        d = s.get(Dish, row.dish_id)
        r = s.get(Restaurant, d.restaurant_id)
        check(user, d, r)
        rid = r.id
        total += d.price * row.quantity
        eta = max(eta, d.prep_minutes + travel_minutes(user, r))
        items.append({"dish_id": d.id, "name": d.name,
                      "quantity": row.quantity, "price": d.price})
    restaurant = s.get(Restaurant, rid) if rid else None
    return {"restaurant_id": rid, "restaurant_name": restaurant.name if restaurant else None,
            "items": items, "total": total, "eta_minutes": eta,
            "over_budget": total > user.budget}

def fingerprint(cart):
    return hashlib.sha256(json.dumps(cart["items"]).encode()).hexdigest()

def add_to_cart(user, dish_id, quantity=1):
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValueError("Quantity must be a whole number")
    if quantity == 0 or abs(quantity) > 20:
        raise ValueError("Quantity must be between 1 and 20 (negative values reduce quantity)")
    with SessionLocal() as s:
        d = s.get(Dish, dish_id)
        if not d:
            raise ValueError("Dish not found")
        row = s.get(CartItem, (user.id, dish_id))
        new_quantity = (row.quantity if row else 0) + quantity
        if new_quantity > 20:
            raise ValueError("Cart quantity cannot exceed 20")
        if new_quantity <= 0:
            if row:
                s.delete(row)
        else:
            check(user, d, s.get(Restaurant, d.restaurant_id))
            other = s.scalar(select(Dish.restaurant_id)
                             .join(CartItem, CartItem.dish_id == Dish.id)
                             .where(CartItem.user_id == user.id,
                                    Dish.restaurant_id != d.restaurant_id))
            if other:
                raise ValueError("Cart has items from another restaurant")
            if row:
                row.quantity = new_quantity
            else:
                s.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=new_quantity))
        s.commit()
        return summary(s, user)

def view_cart(user):
    with SessionLocal() as s:
        return summary(s, user)

def preview_order(user):
    with SessionLocal() as s:
        cart = summary(s, user)
        if not cart["items"]:
            raise ValueError("Cart is empty")
        cid = secrets.token_urlsafe(16)
        s.add(Confirmation(id=cid, user_id=user.id, cart_hash=fingerprint(cart),
                           expires_at=time.time() + 300))
        s.commit()
        return {**cart, "confirmation_id": cid,
                "needs_large_order_confirmation": cart["total"] > 2000}

def place_order(user, confirmation_id, confirm_large=False):
    with SessionLocal() as s:
        c = s.get(Confirmation, confirmation_id)
        if not c or c.user_id != user.id or c.used or c.expires_at < time.time():
            raise ValueError("Invalid or expired confirmation id. Preview again")
        cart = summary(s, user)
        if fingerprint(cart) != c.cart_hash:
            raise ValueError("Cart changed. Preview again")
        if cart["over_budget"]:
            raise ValueError("Order exceeds your saved budget. Reduce the cart total or update your budget before ordering")
        if cart["total"] > 2000 and not confirm_large:
            raise ValueError("Order is above ₹2000. Ask the user to confirm again")
        claimed = s.execute(update(Confirmation)
                            .where(Confirmation.id == c.id, Confirmation.used == False)
                            .values(used=True)).rowcount
        if claimed != 1:
            raise ValueError("Confirmation id already used")
        # Persist restaurant details in the order snapshot for readable history.
        order_items = [{**item, "restaurant_id": cart["restaurant_id"],
                        "restaurant_name": cart["restaurant_name"]}
                       for item in cart["items"]]
        address = s.get(Address, user.id)
        if not address or not address.line.strip():
            raise ValueError("Please add a delivery address before placing your order")
        order = Order(user_id=user.id, items=order_items, total=cart["total"],
                      created_at=time.time(), eta_minutes=cart["eta_minutes"],
                      delivery_address=address.line)
        s.add(order)
        s.execute(delete(CartItem).where(CartItem.user_id == user.id))
        s.commit()
        return describe(order, s)

def describe(o, s=None):
    minutes = (time.time() - o.created_at) / 60
    if o.cancelled:
        status = "CANCELLED"
    elif minutes >= o.eta_minutes:
        status = "DELIVERED"
    elif minutes >= o.eta_minutes * 0.6:
        status = "OUT_FOR_DELIVERY"
    elif minutes >= 3:
        status = "PREPARING"
    elif minutes >= 1:
        status = "ACCEPTED"
    else:
        status = "PLACED"
    first = o.items[0] if o.items else {}
    restaurant_name = first.get("restaurant_name")
    # Older orders may predate restaurant details in the JSON snapshot.
    # Recover the name from the persisted dish_id so history stays readable.
    if not restaurant_name and s is not None and first.get("dish_id"):
        dish = s.get(Dish, first["dish_id"])
        restaurant = s.get(Restaurant, dish.restaurant_id) if dish else None
        restaurant_name = restaurant.name if restaurant else None
    return {"order_id": o.id, "status": status, "items": o.items,
            "restaurant_name": restaurant_name,
            "total": o.total, "eta_minutes": o.eta_minutes,
            "created_at": o.created_at, "delivery_address": o.delivery_address}

def own_order(s, user, order_id):
    o = s.get(Order, order_id)
    if not o or o.user_id != user.id:
        raise ValueError("Order not found")
    return o

def list_orders(user):
    with SessionLocal() as s:
        rows = s.scalars(select(Order).where(Order.user_id == user.id)
                         .order_by(Order.created_at.desc(), Order.id.desc())).all()
        return [describe(order, s) for order in rows]

def track_order(user, order_id):
    with SessionLocal() as s:
        return describe(own_order(s, user, order_id), s)

def cancel_order(user, order_id):
    with SessionLocal() as s:
        o = own_order(s, user, order_id)
        if describe(o, s)["status"] not in ("PLACED", "ACCEPTED"):
            raise ValueError("Too late to cancel")
        o.cancelled = True
        s.commit()
        return describe(o, s)

class Add(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=-20, le=20)

    @classmethod
    def model_validate(cls, value, *args, **kwargs):
        if isinstance(value, dict) and value.get("quantity", 1) == 0:
            raise ValueError("Quantity cannot be zero")
        return super().model_validate(value, *args, **kwargs)

class QuantityUpdate(BaseModel):
    quantity: int = Field(ge=0, le=20)

class Place(BaseModel):
    confirmation_id: str
    confirm_large: bool = False

@router.get("/cart")
def cart_route(user=Depends(current_user)):
    return view_cart(user)

@router.post("/cart")
def add_route(body: Add, user=Depends(current_user)):
    return add_to_cart(user, body.dish_id, body.quantity)

@router.put("/cart/{dish_id}")
def set_cart_quantity_route(dish_id: str, body: QuantityUpdate, user=Depends(current_user)):
    with SessionLocal() as s:
        d = s.get(Dish, dish_id)
        if not d:
            raise ValueError("Dish not found")
        row = s.get(CartItem, (user.id, dish_id))
        if body.quantity == 0:
            if row:
                s.delete(row)
        else:
            check(user, d, s.get(Restaurant, d.restaurant_id))
            if row:
                row.quantity = body.quantity
            else:
                other = s.scalar(select(Dish.restaurant_id).join(CartItem, CartItem.dish_id == Dish.id).where(CartItem.user_id == user.id, Dish.restaurant_id != d.restaurant_id))
                if other:
                    raise ValueError("Cart has items from another restaurant")
                s.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=body.quantity))
        s.commit()
        return summary(s, user)

@router.delete("/cart/{dish_id}")
def remove_cart_item_route(dish_id: str, user=Depends(current_user)):
    with SessionLocal() as s:
        row = s.get(CartItem, (user.id, dish_id))
        if row:
            s.delete(row)
            s.commit()
        return summary(s, user)

@router.post("/orders/preview")
def preview_route(user=Depends(current_user)):
    return preview_order(user)

@router.post("/orders")
def place_route(body: Place, user=Depends(current_user)):
    return place_order(user, body.confirmation_id, body.confirm_large)

@router.get("/orders")
def orders_route(user=Depends(current_user)):
    return list_orders(user)

@router.get("/orders/{order_id}")
def track_route(order_id: int, user=Depends(current_user)):
    return track_order(user, order_id)

@router.post("/orders/{order_id}/cancel")
def cancel_route(order_id: int, user=Depends(current_user)):
    return cancel_order(user, order_id)
