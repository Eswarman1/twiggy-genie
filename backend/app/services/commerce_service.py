import hashlib
import json
from datetime import timedelta
from typing import Optional
from uuid import uuid4
from sqlalchemy.orm import Session
from app.core.security import utcnow_naive
from app.models.entities import (
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    Restaurant,
    User,
)
from app.services.guardrails import (
    HIGH_VALUE_THRESHOLD_INR,
    check_allergen_safety,
    check_diet_safety,
    check_restaurant_open,
    compute_eta_minutes,
    compute_travel_minutes,
    sanitize_untrusted_text,
)
class CommerceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)
def _cart_hash(rows: list[tuple[CartItem, Dish]]) -> str:
    payload = sorted(
        [{"dish_id": c.dish_id, "qty": c.quantity, "price": d.price} for c, d in rows],
        key=lambda x: x["dish_id"],
    )
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
def search_restaurants(
    db: Session,
    user: User,
    query: Optional[str] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = True,
    limit: int = 12,
) -> dict:
    target_city = (city or user.city or "").strip()
    q = db.query(Restaurant)
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))
    restaurants = q.all()
    results = []
    q_lower = query.strip().lower() if query else None
    for r in restaurants:
        travel_min = compute_travel_minutes(user, r)
        safe_dishes = []
        for d in r.dishes:
            diet_ok, _ = check_diet_safety(user, d)
            allergen_ok, _ = check_allergen_safety(user, d)
            if not (diet_ok and allergen_ok):
                continue
            if veg_only and d.veg_type != "veg":
                continue
            if max_price is not None and d.price > max_price:
                continue
            eta = d.prep_minutes + travel_min
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            safe_dishes.append((d, eta))
        if not safe_dishes:
            continue
        if q_lower:
            name_match = q_lower in r.name.lower() or q_lower in r.cuisine.lower()
            matching_dishes = [
                (d, eta) for d, eta in safe_dishes if q_lower in d.name.lower()
            ]
            if not name_match and not matching_dishes:
                continue
            display_dishes = matching_dishes if matching_dishes else safe_dishes
        else:
            display_dishes = safe_dishes
        display_dishes.sort(key=lambda pair: (-pair[0].rating, pair[0].price))
        min_eta = min(eta for _, eta in display_dishes)
        min_dish_price = min(d.price for d, _ in display_dishes)
        results.append(
            {
                "restaurant_id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "description": sanitize_untrusted_text(r.description),
                "rating": r.rating,
                "is_open": r.is_open,
                "open_hours": r.open_hours,
                "price_band": r.price_band,
                "estimated_eta_minutes": min_eta,
                "min_safe_dish_price": min_dish_price,
                "safe_matching_dishes": [
                    {
                        "dish_id": d.id,
                        "name": d.name,
                        "price": d.price,
                        "veg_type": d.veg_type,
                        "jain_friendly": d.jain_friendly,
                        "spice_level": d.spice_level,
                        "allergens": d.allergens or [],
                        "prep_minutes": d.prep_minutes,
                        "eta_minutes": eta,
                        "rating": d.rating,
                    }
                    for d, eta in display_dishes[:5]
                ],
            }
        )
    results.sort(key=lambda item: (-item["rating"], item["estimated_eta_minutes"]))
    return {
        "city": target_city or "All",
        "count": len(results[:limit]),
        "restaurants": results[:limit],
    }
def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    include_unsafe: bool = False,
) -> dict:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id.strip().upper()).first()
    if not r:
        raise CommerceError("NOT_FOUND", f"Restaurant '{restaurant_id}' not found.", 404)
    travel_min = compute_travel_minutes(user, r)
    dishes_out = []
    for d in sorted(r.dishes, key=lambda x: x.id):
        diet_ok, diet_reason = check_diet_safety(user, d)
        allergen_ok, allergen_reason = check_allergen_safety(user, d)
        is_safe = diet_ok and allergen_ok
        if not include_unsafe and not is_safe:
            continue
        if veg_only and d.veg_type != "veg":
            continue
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        dishes_out.append(
            {
                "dish_id": d.id,
                "restaurant_id": d.restaurant_id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens or [],
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "eta_minutes": d.prep_minutes + travel_min,
                "rating": d.rating,
                "safe_for_user": is_safe,
                "safety_note": "" if is_safe else (diet_reason or allergen_reason),
            }
        )
    return {
        "restaurant": {
            "restaurant_id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "description": sanitize_untrusted_text(r.description),
            "rating": r.rating,
            "is_open": r.is_open,
            "open_hours": r.open_hours,
            "travel_minutes": travel_min,
        },
        "dish_count": len(dishes_out),
        "dishes": dishes_out,
    }
def view_cart(db: Session, user: User) -> dict:
    rows = (
        db.query(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.created_at.asc())
        .all()
    )
    if not rows:
        return {
            "restaurant": None,
            "items": [],
            "item_count": 0,
            "total_amount": 0,
            "budget": user.budget,
            "within_budget": True,
            "estimated_eta_minutes": 0,
        }
    rest_id = rows[0][0].restaurant_id
    restaurant = db.query(Restaurant).filter(Restaurant.id == rest_id).first()
    items = []
    total = 0
    max_prep = 0
    total_qty = 0
    for ci, dish in rows:
        line_total = dish.price * ci.quantity
        total += line_total
        total_qty += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        items.append(
            {
                "cart_item_id": ci.id,
                "dish_id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens or [],
                "unit_price": dish.price,
                "quantity": ci.quantity,
                "line_total": line_total,
            }
        )
    eta = compute_eta_minutes(user, restaurant, max_prep) if restaurant else max_prep + 15
    return {
        "restaurant": {
            "restaurant_id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "is_open": restaurant.is_open,
        }
        if restaurant
        else None,
        "items": items,
        "item_count": total_qty,
        "total_amount": total,
        "budget": user.budget,
        "within_budget": total <= user.budget,
        "estimated_eta_minutes": eta,
    }
def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> dict:
    if quantity <= 0 or quantity > 20:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be between 1 and 20.", 400)
    dish = db.query(Dish).filter(Dish.id == dish_id.strip().upper()).first()
    if not dish:
        raise CommerceError("NOT_FOUND", f"Dish '{dish_id}' not found.", 404)
    restaurant = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not restaurant:
        raise CommerceError("NOT_FOUND", "Parent restaurant not found.", 404)
    # Hard code-level guardrails
    open_ok, open_msg = check_restaurant_open(restaurant)
    if not open_ok:
        raise CommerceError("RESTAURANT_CLOSED", open_msg, 400)
    diet_ok, diet_msg = check_diet_safety(user, dish)
    if not diet_ok:
        raise CommerceError("DIET_VIOLATION", diet_msg, 400)
    allergen_ok, allergen_msg = check_allergen_safety(user, dish)
    if not allergen_ok:
        raise CommerceError("ALLERGEN_VIOLATION", allergen_msg, 400)
    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items and existing_items[0].restaurant_id != restaurant.id:
        if replace_cart:
            db.query(CartItem).filter(CartItem.user_id == user.id).delete()
            db.flush()
        else:
            raise CommerceError(
                "DIFFERENT_RESTAURANT",
                f"Your cart has items from another restaurant ({existing_items[0].restaurant_id}). Clear cart or pass replace_cart=True to switch to {restaurant.name}.",
                409,
            )
    existing_dish_item = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing_dish_item:
        existing_dish_item.quantity += quantity
    else:
        db.add(
            CartItem(
                id=str(uuid4()),
                user_id=user.id,
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )
    db.commit()
    cart = view_cart(db, user)
    return {
        "message": f"Added {quantity}x {dish.name} to cart.",
        "cart": cart,
    }
def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    item = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish_id.strip().upper())
        .first()
    )
    if not item:
        raise CommerceError("NOT_FOUND", f"Dish '{dish_id}' is not in your cart.", 404)
    if quantity <= 0:
        db.delete(item)
    else:
        item.quantity = quantity
    db.commit()
    return view_cart(db, user)
def clear_cart(db: Session, user: User) -> dict:
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return view_cart(db, user)
def preview_order(db: Session, user: User) -> dict:
    rows = (
        db.query(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .filter(CartItem.user_id == user.id)
        .all()
    )
    if not rows:
        raise CommerceError("EMPTY_CART", "Your cart is empty. Add items before previewing.", 400)
    rest_id = rows[0][0].restaurant_id
    restaurant = db.query(Restaurant).filter(Restaurant.id == rest_id).first()
    open_ok, open_msg = check_restaurant_open(restaurant)
    if not open_ok:
        raise CommerceError("RESTAURANT_CLOSED", open_msg, 400)
    # Re-verify every item in code before issuing confirmation_id
    for ci, dish in rows:
        diet_ok, diet_msg = check_diet_safety(user, dish)
        if not diet_ok:
            raise CommerceError("DIET_VIOLATION", diet_msg, 400)
        allergen_ok, allergen_msg = check_allergen_safety(user, dish)
        if not allergen_ok:
            raise CommerceError("ALLERGEN_VIOLATION", allergen_msg, 400)
    cart = view_cart(db, user)
    total = cart["total_amount"]
    requires_high_value = total > HIGH_VALUE_THRESHOLD_INR
    expires_at = utcnow_naive() + timedelta(minutes=5)
    conf_id = f"CONF-{uuid4().hex[:12].upper()}"
    conf = OrderConfirmation(
        confirmation_id=conf_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_hash=_cart_hash(rows),
        total_amount=total,
        requires_high_value_confirm=requires_high_value,
        expires_at=expires_at,
        used=False,
    )
    db.add(conf)
    db.commit()
    warnings = []
    if total > user.budget:
        warnings.append(
            f"Cart total Rs.{total} exceeds your default budget of Rs.{user.budget}."
        )
    if requires_high_value:
        warnings.append(
            f"Order total Rs.{total} exceeds Rs.{HIGH_VALUE_THRESHOLD_INR}. Explicit second confirmation (high_value_confirmed=true) is required to place this order."
        )
    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat() + "Z",
        "requires_high_value_confirm": requires_high_value,
        "warnings": warnings,
        "cart": cart,
        "delivery_address": user.address,
    }
def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> dict:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            "CONFIRMATION_REQUIRED",
            "A valid confirmation_id from preview_order is required before placing an order.",
            400,
        )
    conf = (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.confirmation_id == confirmation_id.strip(),
            OrderConfirmation.user_id == user.id,
        )
        .first()
    )
    if not conf:
        raise CommerceError(
            "INVALID_CONFIRMATION",
            "Invalid confirmation_id or it does not belong to the authenticated user.",
            400,
        )
    if conf.used:
        raise CommerceError(
            "CONFIRMATION_USED", "This confirmation_id has already been used.", 400
        )
    if conf.expires_at < utcnow_naive():
        raise CommerceError(
            "CONFIRMATION_EXPIRED",
            "This confirmation_id has expired. Please call preview_order again.",
            400,
        )
    rows = (
        db.query(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .filter(CartItem.user_id == user.id)
        .all()
    )
    if not rows:
        raise CommerceError("EMPTY_CART", "Cannot place order: cart is empty.", 400)
    if _cart_hash(rows) != conf.cart_hash:
        raise CommerceError(
            "CART_CHANGED",
            "Your cart changed after preview_order. Please call preview_order again.",
            409,
        )
    restaurant = db.query(Restaurant).filter(Restaurant.id == conf.restaurant_id).first()
    open_ok, open_msg = check_restaurant_open(restaurant)
    if not open_ok:
        raise CommerceError("RESTAURANT_CLOSED", open_msg, 400)
    for ci, dish in rows:
        diet_ok, diet_msg = check_diet_safety(user, dish)
        if not diet_ok:
            raise CommerceError("DIET_VIOLATION", diet_msg, 400)
        allergen_ok, allergen_msg = check_allergen_safety(user, dish)
        if not allergen_ok:
            raise CommerceError("ALLERGEN_VIOLATION", allergen_msg, 400)
    if conf.requires_high_value_confirm and not high_value_confirmed:
        raise CommerceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total Rs.{conf.total_amount} is above Rs.{HIGH_VALUE_THRESHOLD_INR}. Ask the user to confirm again and pass high_value_confirmed=true.",
            400,
        )
    cart = view_cart(db, user)
    order_id = f"ORD-{uuid4().hex[:10].upper()}"
    now = utcnow_naive()
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=cart["items"],
        total_amount=cart["total_amount"],
        estimated_eta_minutes=cart["estimated_eta_minutes"],
        status="PLACED",
        delivery_address=user.address,
        created_at=now,
        updated_at=now,
    )
    conf.used = True
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    db.refresh(order)
    return _serialize_order(order)
def _serialize_order(order: Order) -> dict:
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "items": order.items,
        "total_amount": order.total_amount,
        "estimated_eta_minutes": order.estimated_eta_minutes,
        "status": order.status,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at.isoformat() + "Z",
        "updated_at": order.updated_at.isoformat() + "Z",
    }
def list_orders(db: Session, user: User) -> list[dict]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return [_serialize_order(o) for o in orders]
def track_order(db: Session, user: User, order_id: str) -> dict:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(
            "NOT_FOUND",
            f"Order '{order_id}' not found for the authenticated user.",
            404,
        )
    return _serialize_order(order)
def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError(
            "NOT_FOUND",
            f"Order '{order_id}' not found for the authenticated user.",
            404,
        )
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        raise CommerceError(
            "CANNOT_CANCEL",
            f"Order '{order_id}' is already {order.status} and cannot be cancelled.",
            400,
        )
    order.status = "CANCELLED"
    order.updated_at = utcnow_naive()
    db.commit()
    db.refresh(order)
    return _serialize_order(order)