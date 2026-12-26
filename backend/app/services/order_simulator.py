import asyncio
from datetime import timedelta
from app.core.config import get_settings
from app.core.security import utcnow_naive
from app.db.database import SessionLocal
from app.models.entities import Order
LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
def advance_orders_once() -> int:
    settings = get_settings()
    interval = max(5, settings.ORDER_SIM_INTERVAL_SECONDS)
    cutoff = utcnow_naive() - timedelta(seconds=interval)
    updated_count = 0
    db = SessionLocal()
    try:
        active_orders = (
            db.query(Order)
            .filter(
                Order.status.in_(LIFECYCLE[:-1]),
                Order.updated_at <= cutoff,
            )
            .all()
        )
        now = utcnow_naive()
        for order in active_orders:
            idx = LIFECYCLE.index(order.status)
            order.status = LIFECYCLE[idx + 1]
            order.updated_at = now
            updated_count += 1
        if updated_count:
            db.commit()
    finally:
        db.close()
    return updated_count
async def order_simulator_loop():
    while True:
        try:
            await asyncio.to_thread(advance_orders_once)
        except Exception:
            pass
        await asyncio.sleep(4)