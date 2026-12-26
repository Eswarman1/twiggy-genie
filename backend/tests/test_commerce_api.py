import pathlib
import sys
from datetime import timedelta
from fastapi.testclient import TestClient
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.core.security import utcnow_naive
from app.db.database import SessionLocal
from app.main import create_app
from app.models.entities import Dish, Order, OrderConfirmation, Restaurant
from app.services.order_simulator import advance_orders_once
def test_auth_signup_login_and_eta():
    with TestClient(create_app()) as client:
        # Demo login works
        r = client.post("/api/auth/login", json={"email": "veg@twiggy.test", "password": "password123"})
        assert r.status_code == 200
        token = r.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        # ETA = prep_minutes + travel_minutes
        menu = client.get("/api/restaurants/R001/menu", headers=headers).json()
        travel = menu["restaurant"]["travel_minutes"]
        assert travel >= 6
        first_dish = menu["dishes"][0]
        assert first_dish["eta_minutes"] == first_dish["prep_minutes"] + travel
def test_expired_confirmation_and_order_simulator():
    with TestClient(create_app()) as client:
        t = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 1000})
        token = t.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        # Add D0001 and preview
        client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
        prev = client.post("/api/orders/preview", headers=headers).json()
        conf_id = prev["confirmation_id"]
        # Force-expire confirmation in DB and assert rejection
        db = SessionLocal()
        try:
            c = db.query(OrderConfirmation).filter(OrderConfirmation.confirmation_id == conf_id).first()
            c.expires_at = utcnow_naive() - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()
        expired_resp = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
        assert expired_resp.status_code == 400
        assert expired_resp.json()["detail"]["code"] == "CONFIRMATION_EXPIRED"
        # Fresh preview -> place order -> test simulator advancement
        prev2 = client.post("/api/orders/preview", headers=headers).json()
        placed = client.post("/api/orders", json={"confirmation_id": prev2["confirmation_id"]}, headers=headers).json()
        assert placed["status"] == "PLACED"
        oid = placed["order_id"]
        db = SessionLocal()
        try:
            ord_row = db.query(Order).filter(Order.id == oid).first()
            ord_row.updated_at = utcnow_naive() - timedelta(seconds=60)
            db.commit()
        finally:
            db.close()
        advance_orders_once()
        tracked = client.get(f"/api/orders/{oid}", headers=headers).json()
        assert tracked["status"] == "ACCEPTED"