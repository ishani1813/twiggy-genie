import json
from pathlib import Path
from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path("data/twiggy_genie_v1")

def load(name):
    return json.loads((DATA / name).read_text())

Base.metadata.create_all(engine)
with SessionLocal() as s:
    if s.query(Restaurant).first():
        print("Already seeded")
    else:
        s.add_all(Restaurant(**r) for r in load("restaurants.json"))
        s.flush()  # restaurants must exist before dishes
        s.add_all(Dish(**d) for d in load("dishes.json"))
        s.commit()
        print("Seeded")
