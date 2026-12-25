import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"


def import_dataset(db: Session, data_dir: Path = DATA_DIR) -> dict[str, int]:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    if len(restaurants) != 120 or len(dishes) != 3000:
        raise ValueError(f"Unexpected source counts: {len(restaurants)} restaurants, {len(dishes)} dishes")
    for row in restaurants:
        existing = db.get(Restaurant, row["id"])
        if existing is None:
            db.add(Restaurant(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    db.flush()
    for row in dishes:
        payload = dict(row)
        payload["allergens"] = ";".join(payload.get("allergens", []))
        existing = db.get(Dish, payload["id"])
        if existing is None:
            db.add(Dish(**payload))
        else:
            for key, value in payload.items():
                setattr(existing, key, value)
    db.commit()
    return {"restaurants": len(restaurants), "dishes": len(dishes)}


def imported_counts(db: Session) -> tuple[int, int]:
    return len(db.scalars(select(Restaurant.id)).all()), len(db.scalars(select(Dish.id)).all())
