import json
import pathlib
from sqlalchemy.orm import Session
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.models.entities import Dish, Restaurant, User
from app.services.guardrails import get_city_coords
def _find_data_dir() -> pathlib.Path:
    candidates = [
        pathlib.Path(__file__).resolve().parents[1] / "data",
        pathlib.Path("../data/twiggy_genie_v1"),
        pathlib.Path("data/twiggy_genie_v1"),
        pathlib.Path(__file__).resolve().parents[3] / "data" / "twiggy_genie_v1",
    ]
    for c in candidates:
        if (c / "restaurants.json").exists():
            return c
    raise FileNotFoundError("Could not find restaurants.json in data/twiggy_genie_v1")
def seed_database(db: Session) -> dict:
    Base.metadata.create_all(bind=engine)
    data_dir = _find_data_dir()
    rest_count = db.query(Restaurant).count()
    dish_count = db.query(Dish).count()
    if rest_count == 0:
        restaurants_raw = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
        for r in restaurants_raw:
            db.add(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    description=r.get("description", ""),
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    rating=float(r.get("rating", 4.0)),
                    open_hours=r.get("open_hours", "10:00-23:00"),
                    is_open=bool(r.get("is_open", True)),
                    price_band=int(r.get("price_band", 2)),
                )
            )
        db.commit()
        rest_count = len(restaurants_raw)
    if dish_count == 0:
        dishes_raw = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
        batch = []
        for d in dishes_raw:
            batch.append(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d.get("jain_friendly", False)),
                    spice_level=int(d.get("spice_level", 2)),
                    allergens=d.get("allergens", []),
                    price=int(d["price"]),
                    prep_minutes=int(d.get("prep_minutes", 15)),
                    rating=float(d.get("rating", 4.0)),
                )
            )
        db.add_all(batch)
        db.commit()
        dish_count = len(dishes_raw)
    demo_users = [
        {
            "id": "demo-user-veg",
            "email": "veg@twiggy.test",
            "name": "Aarav (Veg, No Peanuts)",
            "city": "Bengaluru",
            "address": "Indiranagar 100ft Rd, Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 500,
        },
        {
            "id": "demo-user-jain",
            "email": "jain@twiggy.test",
            "name": "Diya (Jain, No Dairy)",
            "city": "Mumbai",
            "address": "Bandra West, Mumbai",
            "diet": "jain",
            "allergens": ["dairy"],
            "budget": 600,
        },
        {
            "id": "demo-user-nonveg",
            "email": "nonveg@twiggy.test",
            "name": "Kabir (Non-Veg)",
            "city": "Delhi",
            "address": "Connaught Place, Delhi",
            "diet": "nonveg",
            "allergens": [],
            "budget": 1000,
        },
    ]
    for u in demo_users:
        if not db.query(User).filter(User.email == u["email"]).first():
            lat, lng = get_city_coords(u["city"])
            db.add(
                User(
                    id=u["id"],
                    email=u["email"],
                    password_hash=hash_password("password123"),
                    name=u["name"],
                    city=u["city"],
                    address=u["address"],
                    lat=lat,
                    lng=lng,
                    diet=u["diet"],
                    allergens=u["allergens"],
                    budget=u["budget"],
                    is_eval_user=False,
                )
            )
    db.commit()
    return {"restaurants": rest_count, "dishes": dish_count}
if __name__ == "__main__":
    db = SessionLocal()
    try:
        res = seed_database(db)
        print("Seeded successfully:", res)
    finally:
        db.close()