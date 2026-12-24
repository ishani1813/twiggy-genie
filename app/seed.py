import json
from pathlib import Path

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path("data/twiggy_genie_v1")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed_database():
    """Synchronize canonical JSON data without deleting user or order records."""
    Base.metadata.create_all(engine)
    restaurant_rows = load("restaurants.json")
    dish_rows = load("dishes.json")

    with SessionLocal() as session:
        # Load each table once; avoid thousands of individual SELECTs on startup.
        restaurants = {obj.id: obj for obj in session.scalars(select(Restaurant)).all()}
        for row in restaurant_rows:
            obj = restaurants.get(row["id"])
            if obj is None:
                session.add(Restaurant(**row))
            else:
                for key, value in row.items():
                    setattr(obj, key, value)

        session.flush()
        dishes = {obj.id: obj for obj in session.scalars(select(Dish)).all()}
        for row in dish_rows:
            obj = dishes.get(row["id"])
            if obj is None:
                session.add(Dish(**row))
            else:
                for key, value in row.items():
                    setattr(obj, key, value)

        session.commit()

    print(f"Synced {len(restaurant_rows)} restaurants and {len(dish_rows)} dishes")


if __name__ == "__main__":
    seed_database()
