from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.dietary import dish_is_safe
from app.models import Address, CartItem, Dish, OrderConfirmation, OrderEvent, PaymentAttempt, Restaurant, User
from app.payments import RazorpayGateway
from app.services import cart_snapshot, current_cart, haversine_km, order_for_user, place_order as place_order_service, preview_order as preview_order_service

mcp_user_id: ContextVar[int | None] = ContextVar("mcp_user_id", default=None)
mcp_requested_allergens: ContextVar[frozenset[str]] = ContextVar("mcp_requested_allergens", default=frozenset())
mcp = FastMCP(
    "Twiggy + Genie",
    host="0.0.0.0",
    streamable_http_path="/",
    json_response=True,
    stateless_http=True,
)


def _context() -> tuple[Session, User]:
    user_id = mcp_user_id.get()
    if user_id is None:
        raise ValueError("Authenticated user context is missing")
    db = SessionLocal()
    user = db.get(User, user_id)
    if user is None:
        db.close()
        raise ValueError("Authenticated user no longer exists")
    return db, user


def _allergen_context(values: list[str] | None = None) -> set[str]:
    return set(mcp_requested_allergens.get()) | {value.strip().lower() for value in (values or [])}


@mcp.tool()
def search_restaurants(city: str = "", cuisine: str = "", diet: str = "", allergens: list[str] | None = None, max_price: int = 0, min_rating: float = 0.0, max_eta: int = 0) -> list[dict[str, Any]]:
    """Find restaurants in the authenticated user's city, filtered by cuisine, dietary safety, price, rating, and estimated ETA."""
    db, user = _context()
    try:
        target_city = city or user.city
        address = db.scalar(select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)))
        if max_eta and address is None:
            raise ValueError("Add a default delivery address to filter by delivery ETA")
        statement = select(Restaurant).where(Restaurant.city.ilike(target_city))
        if cuisine:
            statement = statement.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
        if min_rating:
            statement = statement.where(Restaurant.rating >= min_rating)
        results = []
        for restaurant in db.scalars(statement.order_by(Restaurant.rating.desc())).all():
            dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.is_available.is_(True))).all()
            safe = [d for d in dishes if dish_is_safe(d, user, requested_allergens=_allergen_context(allergens), diet_override=diet or None)]
            if max_price and not any(d.price <= max_price for d in safe):
                continue
            distance = haversine_km(restaurant.lat, restaurant.lng, address.lat, address.lng) if address else 0
            travel_minutes = int(distance / 25 * 60 + 0.999999) + 5
            if max_eta and not any(d.prep_minutes + travel_minutes <= max_eta for d in safe):
                continue
            results.append({"id": restaurant.id, "name": restaurant.name, "city": restaurant.city, "cuisine": restaurant.cuisine, "description": restaurant.description, "rating": restaurant.rating, "price_band": restaurant.price_band, "is_open": restaurant.is_open, "safe_dish_count": len(safe)})
        return results
    finally:
        db.close()


@mcp.tool()
def get_menu(restaurant_id: str, allergens: list[str] | None = None) -> dict[str, Any]:
    """Get a restaurant's menu, retaining unsafe items but explicitly marking profile safety and availability."""
    db, user = _context()
    try:
        restaurant = db.get(Restaurant, restaurant_id)
        if not restaurant:
            raise ValueError("Restaurant not found")
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)).all()
        return {"restaurant": {"id": restaurant.id, "name": restaurant.name, "city": restaurant.city, "cuisine": restaurant.cuisine, "is_open": restaurant.is_open}, "dishes": [{"id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly, "allergens": d.allergens.split(";") if d.allergens else [], "price": d.price, "prep_minutes": d.prep_minutes, "rating": d.rating, "is_available": d.is_available, "safe_for_profile": dish_is_safe(d, user, requested_allergens=_allergen_context(allergens))} for d in dishes]}
    finally:
        db.close()


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1, allergens: list[str] | None = None) -> dict[str, Any]:
    """Add a safe, available dish to the authenticated user's single-restaurant cart; respects the user's budget."""
    if quantity < 1 or quantity > 50:
        raise ValueError("quantity must be between 1 and 50")
    db, user = _context()
    try:
        dish = db.get(Dish, dish_id)
        restaurant = db.get(Restaurant, dish.restaurant_id) if dish else None
        if not dish or not restaurant:
            raise ValueError("Dish not found")
        if not restaurant.is_open or not dish.is_available:
            raise ValueError("Restaurant is closed or dish is unavailable")
        requested = _allergen_context(allergens)
        if not dish_is_safe(dish, user, requested_allergens=requested):
            raise ValueError("Dish violates dietary or allergen restrictions")
        cart = current_cart(db, user)
        cart.additional_allergens = ";".join(sorted(set(filter(None, cart.additional_allergens.split(";"))) | requested))
        for existing_row in cart.items:
            existing_dish = db.get(Dish, existing_row.dish_id)
            if existing_dish and not dish_is_safe(existing_dish, user, requested_allergens=requested | {value for value in cart.additional_allergens.split(";") if value}):
                db.rollback()
                raise ValueError("Requested allergens make an existing cart item unsafe")
        for row in cart.items:
            other = db.get(Dish, row.dish_id)
            if other and other.restaurant_id != dish.restaurant_id:
                raise ValueError("A cart can contain dishes from one restaurant only")
        existing = next((row for row in cart.items if row.dish_id == dish_id), None)
        if existing:
            existing.quantity += quantity
        else:
            cart.items.append(CartItem(dish_id=dish_id, quantity=quantity))
        db.flush()
        snapshot = cart_snapshot(db, user)
        if user.default_budget is not None and snapshot["subtotal"] > user.default_budget:
            db.rollback()
            raise ValueError("Adding this dish would exceed the user's budget")
        db.commit()
        return cart_snapshot(db, user)
    finally:
        db.close()


@mcp.tool()
def view_cart() -> dict[str, Any]:
    """View the authenticated user's cart and its current subtotal."""
    db, user = _context()
    try:
        return cart_snapshot(db, user)
    finally:
        db.close()


@mcp.tool()
def preview_order(address_id: int = 0) -> dict[str, Any]:
    """Revalidate cart safety, availability, restaurant status, and budget; returns a user-bound single-use confirmation ID. Does not place the order."""
    db, user = _context()
    try:
        return preview_order_service(db, user, address_id or None)
    finally:
        db.close()


@mcp.tool()
def place_order(confirmation_id: str, payment_attempt_id: str = "", address_id: int = 0, additional_approval: bool = False) -> dict[str, Any]:
    """Place an order only with a verified payment attempt and an unexpired, unused confirmation ID."""
    db, user = _context()
    try:
        if not payment_attempt_id:
            confirmation = db.get(OrderConfirmation, confirmation_id)
            if not confirmation or confirmation.user_id != user.id:
                raise ValueError("Confirmation is invalid for this user")
            now = datetime.now(timezone.utc)
            payment_attempt_id = str(uuid4())
            db.add(PaymentAttempt(public_id=payment_attempt_id, user_id=user.id, confirmation_id=confirmation_id, address_id=address_id or None, method="COD", status="COD_PENDING", amount_paise=confirmation.total * 100))
            db.flush()
        return place_order_service(db, user, confirmation_id, address_id or None, additional_approval, payment_attempt_id)
    finally:
        db.close()


@mcp.tool()
def track_order(order_id: str) -> dict[str, Any]:
    """Track an order belonging to the authenticated user."""
    db, user = _context()
    try:
        order = order_for_user(db, user, order_id)
        return {"order_id": order.public_id, "status": order.status, "eta_minutes": order.eta_minutes, "total": order.total, "payment_method": order.payment_method, "payment_status": order.payment_status, "events": [{"status": e.status, "created_at": e.created_at.isoformat() if e.created_at else None} for e in order.events]}
    finally:
        db.close()


@mcp.tool()
def cancel_order(order_id: str) -> dict[str, str]:
    """Cancel an owned order before delivery begins; completed or cancelled orders cannot advance."""
    db, user = _context()
    try:
        order = order_for_user(db, user, order_id)
        if order.status not in {"PLACED", "ACCEPTED", "PREPARING", "FOOD_READY", "OUT_FOR_DELIVERY"}:
            raise ValueError("This order can no longer be cancelled")
        attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.order_public_id == order.public_id))
        if order.payment_status == "PAID" and attempt and attempt.provider_payment_id:
            try:
                refund = RazorpayGateway().refund(attempt.provider_payment_id, order.total * 100)
                attempt.refund_id = refund.get("id")
                attempt.refund_status = refund.get("status", "pending").upper()
                order.payment_status = "REFUNDED" if refund.get("status") == "processed" else "REFUND_PENDING"
            except HTTPException:
                attempt.refund_status = "PENDING"
                order.payment_status = "REFUND_PENDING"
        order.status = "CANCELLED"
        order.cancelled_at = datetime.now(timezone.utc)
        db.add(OrderEvent(order_id=order.id, status="CANCELLED"))
        db.commit()
        return {"order_id": order.public_id, "status": order.status, "payment_status": order.payment_status, "message": "Your order has been cancelled"}
    finally:
        db.close()
