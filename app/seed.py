import json
from pathlib import Path

from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path("data/twiggy_genie_v1")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed_database():
    """Idempotently synchronize the checked-in dataset into the active database.

    Existing rows are updated by primary key; new rows are inserted. Rows are not
    deleted, so user carts/orders and their foreign keys are not disrupted.
    """
    Base.metadata.create_all(engine)
    restaurant_rows = load("restaurants.json")
    dish_rows = load("dishes.json")

    with SessionLocal() as session:
        for row in restaurant_rows:
            obj = session.get(Restaurant, row["id"])
            if obj is None:
                session.add(Restaurant(**row))
            else:
                for key, value in row.items():
                    setattr(obj, key, value)

        session.flush()  # ensure all restaurant rows exist before dishes

        for row in dish_rows:
            obj = session.get(Dish, row["id"])
            if obj is None:
                session.add(Dish(**row))
            else:
                for key, value in row.items():
                    setattr(obj, key, value)

        session.commit()

    print(f"Synced {len(restaurant_rows)} restaurants and {len(dish_rows)} dishes")


if __name__ == "__main__":
    seed_database()
