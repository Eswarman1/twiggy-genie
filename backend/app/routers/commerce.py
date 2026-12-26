from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.entities import User
from app.schemas.commerce import (
    AddToCartRequest,
    PlaceOrderRequest,
    UpdateCartItemRequest,
)
from app.services import commerce_service
from app.services.commerce_service import CommerceError
router = APIRouter(prefix="/api", tags=["commerce"])
def _handle(fn):
    try:
        return fn()
    except CommerceError as e:
        raise HTTPException(
            status_code=e.status_code, detail={"code": e.code, "message": e.message}
        )
@router.get("/restaurants")
def list_restaurants(
    query: Optional[str] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = True,
    limit: int = 12,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(
        lambda: commerce_service.search_restaurants(
            db,
            current_user,
            query=query,
            city=city,
            cuisine=cuisine,
            veg_only=veg_only,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_minutes=max_eta_minutes,
            open_only=open_only,
            limit=limit,
        )
    )
@router.get("/restaurants/{restaurant_id}/menu")
def get_restaurant_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    include_unsafe: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(
        lambda: commerce_service.get_menu(
            db,
            current_user,
            restaurant_id=restaurant_id,
            veg_only=veg_only,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            include_unsafe=include_unsafe,
        )
    )
@router.get("/cart")
def get_cart(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _handle(lambda: commerce_service.view_cart(db, current_user))
@router.post("/cart/items")
def add_cart_item(
    payload: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(
        lambda: commerce_service.add_to_cart(
            db,
            current_user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            replace_cart=payload.replace_cart,
        )
    )
@router.put("/cart/items/{dish_id}")
def update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(
        lambda: commerce_service.update_cart_item(
            db, current_user, dish_id=dish_id, quantity=payload.quantity
        )
    )
@router.delete("/cart")
def clear_user_cart(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _handle(lambda: commerce_service.clear_cart(db, current_user))
@router.post("/orders/preview")
def preview_user_order(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _handle(lambda: commerce_service.preview_order(db, current_user))
@router.post("/orders")
def place_user_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(
        lambda: commerce_service.place_order(
            db,
            current_user,
            confirmation_id=payload.confirmation_id,
            high_value_confirmed=payload.high_value_confirmed,
        )
    )
@router.get("/orders")
def get_user_orders(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _handle(lambda: commerce_service.list_orders(db, current_user))
@router.get("/orders/{order_id}")
def get_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(lambda: commerce_service.track_order(db, current_user, order_id))
@router.post("/orders/{order_id}/cancel")
def cancel_user_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _handle(lambda: commerce_service.cancel_order(db, current_user, order_id))