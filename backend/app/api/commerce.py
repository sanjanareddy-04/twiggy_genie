from datetime import datetime, timedelta, timezone
import secrets
import asyncio
from uuid import uuid4
import json

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal, get_db
from app.config import settings
from app.dependencies import get_current_user
from app.dietary import KNOWN_ALLERGENS, dish_is_safe
from app.models import Address, CartItem, Dish, GroupCartItem, GroupMember, GroupOrder, Order, OrderConfirmation, OrderEvent, PaymentAttempt, Restaurant, User
from app.schemas import CartAddRequest, CartQuantityRequest, GroupCartAddRequest, GroupCreate, PaymentCollectionRequest, PaymentInitRequest, PaymentVerifyRequest, PlaceOrderRequest, PreviewRequest
from app.services import cart_snapshot, current_cart, haversine_km, order_for_user, place_order, preview_order
from app.payments import RazorpayGateway, verify_checkout_signature, verify_webhook_signature

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
def search_restaurants(city: str | None = None, cuisine: str | None = None, diet: str | None = None, allergens: list[str] = Query(default=[]), max_price: int | None = Query(default=None, gt=0), min_rating: float | None = Query(default=None, ge=0, le=5), max_eta: int | None = Query(default=None, gt=0), q: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    statement = select(Restaurant)
    search_city = city or user.city
    if search_city:
        statement = statement.where(Restaurant.city.ilike(search_city))
    if cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)
    if q:
        statement = statement.where(Restaurant.name.ilike(f"%{q}%"))
    restaurants = db.scalars(statement.order_by(Restaurant.rating.desc())).all()
    delivery_address = db.scalar(select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)))
    if max_eta is not None and delivery_address is None:
        raise HTTPException(422, "Add a default delivery address to filter by delivery ETA")
    results = []
    for restaurant in restaurants:
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.is_available.is_(True))).all()
        safe_dishes = [dish for dish in dishes if dish_is_safe(dish, user, requested_allergens={value.lower() for value in allergens}, diet_override=diet)]
        if max_price is not None and not any(dish.price <= max_price for dish in safe_dishes):
            continue
        distance = haversine_km(restaurant.lat, restaurant.lng, delivery_address.lat, delivery_address.lng) if delivery_address else 0
        travel_minutes = int(distance / 25 * 60 + 0.999999) + 5
        if max_eta is not None and not any(dish.prep_minutes + travel_minutes <= max_eta for dish in safe_dishes):
            continue
        results.append({"id": restaurant.id, "name": restaurant.name, "city": restaurant.city, "cuisine": restaurant.cuisine, "description": restaurant.description, "rating": restaurant.rating, "price_band": restaurant.price_band, "is_open": restaurant.is_open, "available_safe_dishes": len(safe_dishes)})
    return results


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)).all()
    cart = current_cart(db, user, create=False)
    cart_allergens = {value for value in cart.additional_allergens.split(";") if value} if cart else set()
    safe = [{"id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly, "spice_level": d.spice_level, "allergens": d.allergens.split(";") if d.allergens else [], "price": d.price, "prep_minutes": d.prep_minutes, "rating": d.rating, "is_available": d.is_available, "safe_for_profile": dish_is_safe(d, user, requested_allergens=cart_allergens)} for d in dishes]
    return {"restaurant": {"id": restaurant.id, "name": restaurant.name, "city": restaurant.city, "cuisine": restaurant.cuisine, "is_open": restaurant.is_open, "rating": restaurant.rating}, "dishes": safe}


@router.get("/cart")
def view_cart(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return cart_snapshot(db, user)


@router.post("/cart/items", status_code=201)
def add_to_cart(body: CartAddRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    dish = db.get(Dish, body.dish_id)
    if dish is None:
        raise HTTPException(404, "Dish not found")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant or not restaurant.is_open:
        raise HTTPException(409, "Restaurant is closed and cannot accept orders")
    if not dish.is_available:
        raise HTTPException(409, "Dish is unavailable")
    requested_allergens = {value.strip().lower() for value in body.allergens}
    if requested_allergens - KNOWN_ALLERGENS:
        raise HTTPException(422, "Cannot verify one or more requested allergen restrictions")
    cart = current_cart(db, user)
    effective_allergens = requested_allergens | {value for value in cart.additional_allergens.split(";") if value}
    if not dish_is_safe(dish, user, requested_allergens=effective_allergens):
        db.rollback()
        raise HTTPException(422, "Dish violates dietary or allergen restrictions")
    cart.additional_allergens = ";".join(sorted(effective_allergens))
    for existing_row in cart.items:
        existing_dish = db.get(Dish, existing_row.dish_id)
        if existing_dish and not dish_is_safe(existing_dish, user, requested_allergens=effective_allergens):
            db.rollback()
            raise HTTPException(422, "The requested allergen restriction makes an existing cart item unsafe")
    existing_ids = {row.dish_id for row in cart.items}
    for dish_id in existing_ids:
        other = db.get(Dish, dish_id)
        if other and other.restaurant_id != dish.restaurant_id:
            raise HTTPException(409, "A cart can contain dishes from one restaurant only")
    item = next((row for row in cart.items if row.dish_id == dish.id), None)
    if item:
        item.quantity += body.quantity
    else:
        cart.items.append(CartItem(dish_id=dish.id, quantity=body.quantity))
    db.flush()
    snapshot = cart_snapshot(db, user)
    if user.default_budget is not None and snapshot["subtotal"] > user.default_budget:
        db.rollback()
        raise HTTPException(422, "Adding this dish would exceed your budget")
    db.commit()
    return cart_snapshot(db, user)


@router.patch("/cart/items/{dish_id}")
def update_cart_item(dish_id: str, body: CartQuantityRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    cart = current_cart(db, user, create=False)
    item = next((row for row in cart.items if row.dish_id == dish_id), None) if cart else None
    if item is None:
        raise HTTPException(404, "Cart item not found")
    item.quantity = body.quantity
    snapshot = cart_snapshot(db, user)
    if user.default_budget is not None and snapshot["subtotal"] > user.default_budget:
        db.rollback()
        raise HTTPException(422, "Quantity would exceed your budget")
    db.commit()
    return cart_snapshot(db, user)


@router.delete("/cart/items/{dish_id}")
def remove_cart_item(dish_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    cart = current_cart(db, user, create=False)
    item = next((row for row in cart.items if row.dish_id == dish_id), None) if cart else None
    if item is None:
        raise HTTPException(404, "Cart item not found")
    db.delete(item)
    db.commit()
    return cart_snapshot(db, user)


@router.post("/orders/preview")
def preview(body: PreviewRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return preview_order(db, user, body.address_id)


@router.post("/orders")
def create_order(body: PlaceOrderRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return place_order(db, user, body.confirmation_id, body.address_id, body.additional_approval, body.payment_attempt_id)


@router.get("/orders")
def list_orders(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).options(joinedload(Order.items)).order_by(Order.created_at.desc())).unique().all()
    return [{"order_id": order.public_id, "restaurant_id": order.restaurant_id, "status": order.status, "total": order.total, "eta_minutes": order.eta_minutes, "payment_method": order.payment_method, "payment_status": order.payment_status, "created_at": order.created_at.isoformat() if order.created_at else None, "customer_name": order.customer_name, "customer_email": order.customer_email, "delivery_address": order.delivery_address, "delivery_city": order.delivery_city, "items": [{"name": item.dish_name, "quantity": item.quantity, "unit_price": item.unit_price} for item in order.items]} for order in orders]


@router.get("/orders/{order_id}")
def track_order(order_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    order = order_for_user(db, user, order_id)
    return {"order_id": order.public_id, "status": order.status, "eta_minutes": order.eta_minutes, "total": order.total, "payment_method": order.payment_method, "payment_status": order.payment_status, "created_at": order.created_at.isoformat() if order.created_at else None, "customer_name": order.customer_name, "customer_email": order.customer_email, "delivery_address": order.delivery_address, "delivery_city": order.delivery_city, "items": [{"name": item.dish_name, "quantity": item.quantity, "unit_price": item.unit_price} for item in order.items], "events": [{"status": event.status, "created_at": event.created_at.isoformat() if event.created_at else None} for event in order.events]}


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    order = db.scalar(select(Order).where(Order.public_id == order_id, Order.user_id == user.id).with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.status not in {"PLACED", "ACCEPTED", "PREPARING", "FOOD_READY", "OUT_FOR_DELIVERY"}:
        raise HTTPException(409, "This order can no longer be cancelled")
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


@router.post("/admin/orders/{order_id}/advance")
def advance_order(order_id: str, x_admin_token: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    if not settings.admin_api_token or not x_admin_token or not secrets.compare_digest(x_admin_token, settings.admin_api_token):
        raise HTTPException(401, "Administrative authorization required")
    order = db.scalar(select(Order).where(Order.public_id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.status not in {"PLACED", "ACCEPTED", "PREPARING", "FOOD_READY", "OUT_FOR_DELIVERY"}:
        raise HTTPException(409, "This order cannot advance")
    next_status = {"PLACED": "ACCEPTED", "ACCEPTED": "PREPARING", "PREPARING": "FOOD_READY", "FOOD_READY": "OUT_FOR_DELIVERY", "OUT_FOR_DELIVERY": "DELIVERED"}[order.status]
    order.status = next_status
    db.add(OrderEvent(order_id=order.id, status=next_status))
    db.commit()
    return {"order_id": order.public_id, "status": next_status}


@router.post("/groups", status_code=201)
def create_group(body: GroupCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    group = GroupOrder(public_id=str(uuid4()), owner_id=user.id, name=body.name)
    db.add(group)
    db.flush()
    db.add(GroupMember(group_id=group.id, user_id=user.id))
    db.commit()
    return {"group_id": group.public_id, "name": group.name, "share_url": f"/group/{group.public_id}", "status": group.status}


@router.get("/groups/{group_id}")
def get_group(group_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    group = db.scalar(select(GroupOrder).where(GroupOrder.public_id == group_id))
    if group is None:
        raise HTTPException(404, "Group order not found")
    members = db.scalars(select(GroupMember).where(GroupMember.group_id == group.id)).all()
    items = db.scalars(select(GroupCartItem).where(GroupCartItem.group_id == group.id)).all()
    lines = []
    for item in items:
        dish = db.get(Dish, item.dish_id)
        if dish:
            lines.append({"dish_id": dish.id, "name": dish.name, "quantity": item.quantity, "unit_price": dish.price, "member_user_id": item.user_id})
    return {"group_id": group.public_id, "name": group.name, "status": group.status, "owner_id": group.owner_id, "member_count": len(members), "items": lines}


@router.post("/groups/{group_id}/join")
def join_group(group_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    group = db.scalar(select(GroupOrder).where(GroupOrder.public_id == group_id))
    if group is None:
        raise HTTPException(404, "Group order not found")
    if group.status != "open":
        raise HTTPException(409, "This group order is closed")
    existing = db.scalar(select(GroupMember).where(GroupMember.group_id == group.id, GroupMember.user_id == user.id))
    if existing is None:
        db.add(GroupMember(group_id=group.id, user_id=user.id))
        db.commit()
    return get_group(group_id, db, user)


@router.post("/groups/{group_id}/items", status_code=201)
def add_group_item(group_id: str, body: GroupCartAddRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    group = db.scalar(select(GroupOrder).where(GroupOrder.public_id == group_id))
    if group is None:
        raise HTTPException(404, "Group order not found")
    if group.status != "open":
        raise HTTPException(409, "This group order is closed")
    member = db.scalar(select(GroupMember).where(GroupMember.group_id == group.id, GroupMember.user_id == user.id))
    if member is None:
        raise HTTPException(403, "Join the group before adding items")
    dish = db.get(Dish, body.dish_id)
    restaurant = db.get(Restaurant, dish.restaurant_id) if dish else None
    if dish is None or restaurant is None:
        raise HTTPException(404, "Dish not found")
    if not restaurant.is_open or not dish.is_available:
        raise HTTPException(409, "Restaurant or dish is unavailable")
    if not dish_is_safe(dish, user):
        raise HTTPException(422, "Dish violates the member's dietary or allergen restrictions")
    existing = db.scalar(select(GroupCartItem).where(GroupCartItem.group_id == group.id, GroupCartItem.user_id == user.id, GroupCartItem.dish_id == dish.id))
    if existing:
        existing.quantity += body.quantity
    else:
        db.add(GroupCartItem(group_id=group.id, user_id=user.id, dish_id=dish.id, quantity=body.quantity))
    db.commit()
    return get_group(group_id, db, user)


@router.post("/groups/{group_id}/load-to-cart")
def load_group_to_cart(group_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    group = db.scalar(select(GroupOrder).where(GroupOrder.public_id == group_id))
    if group is None:
        raise HTTPException(404, "Group order not found")
    if group.owner_id != user.id:
        raise HTTPException(403, "Only the group host can load items into the host cart")
    items = db.scalars(select(GroupCartItem).where(GroupCartItem.group_id == group.id)).all()
    if not items:
        raise HTTPException(400, "The group cart is empty")
    restaurant_ids = set()
    cart = current_cart(db, user)
    for existing in list(cart.items):
        db.delete(existing)
    db.flush()
    for item in items:
        dish = db.get(Dish, item.dish_id)
        member = db.get(User, item.user_id)
        if dish is None or member is None:
            raise HTTPException(409, "A group item is no longer available")
        if not dish_is_safe(dish, member):
            raise HTTPException(422, "A group item violates a member's dietary or allergen restrictions")
        restaurant_ids.add(dish.restaurant_id)
    if len(restaurant_ids) != 1:
        raise HTTPException(409, "Group items must come from one restaurant")
    for item in items:
        cart.items.append(CartItem(dish_id=item.dish_id, quantity=item.quantity))
    db.commit()
    group.status = "loaded"
    db.commit()
    return cart_snapshot(db, user)


@router.get("/suggestions")
def suggestions(weather: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    hour = datetime.now().hour
    meal_period = "breakfast" if hour < 11 else "lunch" if hour < 16 else "dinner" if hour < 22 else "late-night"
    weather_key = (weather or "balanced").lower()
    if weather_key in {"rain", "rainy", "cold", "monsoon"}:
        preferred = {"South Indian", "North Indian", "Biryani", "Street Food"}
        description = "Warm, comforting picks for rainy or cold weather"
    elif weather_key in {"hot", "sunny", "summer"}:
        preferred = {"Healthy", "South Indian", "Desserts"}
        description = "Light, fresh picks for warm weather"
    else:
        preferred = {"Healthy", "North Indian", "South Indian", "Biryani", "Chinese", "Desserts", "Seafood", "Street Food"}
        description = f"Balanced picks for {meal_period}"
    statement = select(Restaurant).where(Restaurant.city.ilike(user.city), Restaurant.is_open.is_(True), Restaurant.cuisine.in_(preferred)).order_by(Restaurant.rating.desc())
    restaurants = db.scalars(statement.limit(12)).all()
    picks = []
    for restaurant in restaurants:
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.is_available.is_(True)).limit(25)).all()
        safe = [dish for dish in dishes if dish_is_safe(dish, user)]
        if safe:
            dish = min(safe, key=lambda row: (row.price, -row.rating))
            picks.append({"restaurant_id": restaurant.id, "restaurant": restaurant.name, "dish_id": dish.id, "dish": dish.name, "price": dish.price, "cuisine": restaurant.cuisine})
    return {"meal_period": meal_period, "weather": weather_key, "headline": description, "picks": picks}


@router.get("/users/me/preference-memory")
def preference_memory(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(20)).all()
    restaurant_ids = [order.restaurant_id for order in orders]
    cuisines = []
    for restaurant_id in dict.fromkeys(restaurant_ids):
        restaurant = db.get(Restaurant, restaurant_id)
        if restaurant:
            cuisines.append(restaurant.cuisine)
    dish_names = []
    for order in orders:
        dish_names.extend(item.dish_name for item in order.items)
    recent_names = list(dict.fromkeys(dish_names))[:8]
    recent_cuisines = list(dict.fromkeys(cuisines))[:5]
    return {"diet": user.diet, "allergens": [value for value in user.allergens.split(";") if value], "default_budget": user.default_budget, "previous_order_count": len(orders), "recent_dishes": recent_names, "preferred_cuisines": recent_cuisines}


@router.get("/orders/{order_id}/stream")
async def stream_order(order_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    order = order_for_user(db, user, order_id)

    async def event_stream():
        last_status = None
        for _ in range(180):
            with SessionLocal() as polling_db:
                current = order_for_user(polling_db, user, order_id)
                payload_status = current.status
            if payload_status != last_status:
                yield f"event: status\ndata: {payload_status}\n\n"
                last_status = payload_status
            if payload_status in {"DELIVERED", "CANCELLED"}:
                break
            await asyncio.sleep(2)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/payments/initiate")
def initiate_payment(body: PaymentInitRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    confirmation = db.get(OrderConfirmation, body.confirmation_id)
    now = datetime.now(timezone.utc)
    if not confirmation or confirmation.user_id != user.id:
        raise HTTPException(403, "Confirmation is invalid for this user")
    expires = confirmation.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if confirmation.used_at is not None or expires <= now:
        raise HTTPException(409, "Order confirmation has expired")
    if confirmation.requires_high_value_approval and not body.additional_approval:
        raise HTTPException(428, "Explicit additional approval is required for orders above ₹2,000")
    delivery_address = db.scalar(select(Address).where(Address.user_id == user.id, Address.id == body.address_id)) if body.address_id else db.scalar(select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)))
    if delivery_address is None:
        raise HTTPException(422, "Choose a valid delivery address before payment")

    public_id = str(uuid4())
    amount_paise = confirmation.total * 100
    if body.method == "COD":
        attempt = PaymentAttempt(public_id=public_id, user_id=user.id, confirmation_id=confirmation.id, address_id=delivery_address.id, method="COD", status="COD_PENDING", amount_paise=amount_paise, additional_approval=body.additional_approval)
        db.add(attempt)
        db.commit()
        return {"payment_attempt_id": public_id, "method": "COD", "status": "COD_PENDING", "amount": confirmation.total}

    gateway = RazorpayGateway()
    notes = {"payment_attempt_id": public_id, "confirmation_id": confirmation.id, "user_id": str(user.id)}
    response: dict = {"payment_attempt_id": public_id, "method": body.method, "status": "PENDING", "amount": confirmation.total, "key_id": gateway.key_id}
    if body.method == "UPI" and body.upi_mode == "qr":
        qr = gateway.create_upi_qr(amount_paise, confirmation.id, notes)
        provider_expiry = datetime.fromtimestamp(qr["close_by"], timezone.utc) if qr.get("close_by") else now + timedelta(minutes=10)
        attempt = PaymentAttempt(public_id=public_id, user_id=user.id, confirmation_id=confirmation.id, address_id=delivery_address.id, method="UPI", status="PENDING", provider_qr_id=qr["id"], provider_qr_url=qr.get("image_url"), provider_expires_at=provider_expiry, amount_paise=amount_paise, additional_approval=body.additional_approval)
        response.update({"qr_id": qr["id"], "qr_url": qr.get("image_url"), "expires_at": provider_expiry.isoformat()})
    else:
        provider_order = gateway.create_order(amount_paise, public_id, notes)
        attempt = PaymentAttempt(public_id=public_id, user_id=user.id, confirmation_id=confirmation.id, address_id=delivery_address.id, method=body.method, status="PENDING", provider_order_id=provider_order["id"], amount_paise=amount_paise, additional_approval=body.additional_approval)
        response["razorpay_order_id"] = provider_order["id"]
    db.add(attempt)
    db.commit()
    return response


def _order_result(order: Order) -> dict:
    return {"order_id": order.public_id, "order_status": order.status, "total": order.total, "eta_minutes": order.eta_minutes, "payment_method": order.payment_method, "payment_status": order.payment_status}


def _settle_provider_payment(db: Session, attempt: PaymentAttempt, provider_payment: dict) -> dict:
    if attempt.status == "REFUND_PENDING":
        return {"payment_attempt_id": attempt.public_id, "status": attempt.status, "message": "Payment was captured but the order could not be placed; refund is pending"}
    if attempt.order_public_id:
        existing_order = db.scalar(select(Order).where(Order.public_id == attempt.order_public_id))
        if existing_order:
            return {"payment_attempt_id": attempt.public_id, "status": "PAID", **_order_result(existing_order)}
    expected_order_id = attempt.provider_order_id
    if expected_order_id and provider_payment.get("order_id") != expected_order_id:
        raise HTTPException(409, "Provider payment is not linked to this order")
    if attempt.provider_qr_id and provider_payment.get("qr_code_id") != attempt.provider_qr_id:
        raise HTTPException(409, "Provider payment is not linked to this UPI QR code")
    if provider_payment.get("currency") != "INR" or provider_payment.get("amount") != attempt.amount_paise:
        raise HTTPException(409, "Provider payment amount or currency does not match the order")
    expected_method = "upi" if attempt.method == "UPI" else "card"
    if provider_payment.get("method") != expected_method:
        if provider_payment.get("status") == "captured":
            attempt.provider_payment_id = provider_payment.get("id")
            try:
                refund = RazorpayGateway().refund(provider_payment["id"], attempt.amount_paise)
                attempt.refund_id = refund.get("id")
                attempt.refund_status = refund.get("status", "pending").upper()
            except HTTPException:
                attempt.refund_status = "PENDING"
            attempt.status = "REFUND_PENDING"
            attempt.failure_reason = "Captured payment method did not match the selected method"
        else:
            attempt.status = "FAILED"
            attempt.failure_reason = "Payment method did not match the selected method"
        db.commit()
        return {"payment_attempt_id": attempt.public_id, "status": attempt.status, "message": attempt.failure_reason}
    if provider_payment.get("status") == "authorized":
        provider_payment = RazorpayGateway().capture(provider_payment["id"], attempt.amount_paise)
    if provider_payment.get("status") != "captured":
        if provider_payment.get("status") == "failed":
            attempt.status = "FAILED"
            attempt.failure_reason = provider_payment.get("error_description") or "Payment was declined"
            db.commit()
        return {"payment_attempt_id": attempt.public_id, "status": attempt.status, "message": attempt.failure_reason}
    attempt.provider_payment_id = provider_payment["id"]
    attempt.status = "PAID"
    attempt.verified_at = datetime.now(timezone.utc)
    db.commit()
    user = db.get(User, attempt.user_id)
    if user is None:
        raise HTTPException(404, "Payment customer no longer exists")
    try:
        result = place_order(db, user, attempt.confirmation_id, attempt.address_id, attempt.additional_approval, attempt.public_id)
    except HTTPException as exc:
        try:
            refund = RazorpayGateway().refund(attempt.provider_payment_id, attempt.amount_paise)
            attempt.refund_id = refund.get("id")
            attempt.refund_status = refund.get("status", "pending").upper()
        except HTTPException:
            attempt.refund_status = "PENDING"
        attempt.status = "REFUND_PENDING"
        attempt.failure_reason = f"Payment captured but order placement failed: {exc.detail}"
        db.commit()
        raise HTTPException(409, "Payment was captured but this order could not be placed; refund processing has started") from exc
    return {"payment_attempt_id": attempt.public_id, "status": "PAID", "order_id": result["order_id"], "order_status": result["status"], "total": result["total"], "eta_minutes": result["eta_minutes"], "payment_method": result["payment_method"], "payment_status": result["payment_status"]}


def _refresh_payment(db: Session, attempt: PaymentAttempt) -> dict:
    if attempt.status == "PAID" and attempt.order_public_id:
        order = db.scalar(select(Order).where(Order.public_id == attempt.order_public_id))
        return {"payment_attempt_id": attempt.public_id, "status": "PAID", **(_order_result(order) if order else {})}
    gateway = RazorpayGateway()
    if attempt.provider_qr_id:
        qr_payments = gateway.qr_payments(attempt.provider_qr_id).get("items", [])
        for payment in qr_payments:
            if payment.get("status") in {"captured", "authorized", "failed"}:
                result = _settle_provider_payment(db, attempt, payment)
                if result["status"] == "PAID" or result["status"] == "FAILED":
                    return result
        if attempt.provider_expires_at:
            expiry = attempt.provider_expires_at
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= datetime.now(timezone.utc):
                attempt.status = "EXPIRED"
                db.commit()
                return {"payment_attempt_id": attempt.public_id, "status": "EXPIRED", "qr_url": attempt.provider_qr_url}
    elif attempt.provider_order_id:
        provider_order = gateway.request("GET", f"/orders/{attempt.provider_order_id}/payments")
        for payment in provider_order.get("items", []):
            if payment.get("status") in {"captured", "authorized", "failed"}:
                result = _settle_provider_payment(db, attempt, payment)
                if result["status"] == "PAID" or result["status"] == "FAILED":
                    return result
    return {"payment_attempt_id": attempt.public_id, "status": attempt.status, "qr_url": attempt.provider_qr_url}


@router.post("/payments/{payment_attempt_id}/verify")
def verify_payment(payment_attempt_id: str, body: PaymentVerifyRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.public_id == payment_attempt_id, PaymentAttempt.user_id == user.id).with_for_update())
    if not attempt:
        raise HTTPException(404, "Payment attempt not found")
    if attempt.provider_order_id != body.razorpay_order_id or not verify_checkout_signature(body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature):
        raise HTTPException(400, "Payment signature is invalid")
    if attempt.status == "PAID" and attempt.order_public_id:
        order = db.scalar(select(Order).where(Order.public_id == attempt.order_public_id))
        return {"payment_attempt_id": attempt.public_id, "status": "PAID", **(_order_result(order) if order else {})}
    return _settle_provider_payment(db, attempt, RazorpayGateway().payment(body.razorpay_payment_id))


@router.get("/payments/{payment_attempt_id}")
def payment_status(payment_attempt_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.public_id == payment_attempt_id, PaymentAttempt.user_id == user.id).with_for_update())
    if not attempt:
        raise HTTPException(404, "Payment attempt not found")
    if attempt.status == "PAID" and attempt.order_public_id:
        order = db.scalar(select(Order).where(Order.public_id == attempt.order_public_id, Order.user_id == user.id))
        return {"payment_attempt_id": attempt.public_id, "status": "PAID", **(_order_result(order) if order else {})}
    if attempt.method == "COD" or attempt.status in {"FAILED", "EXPIRED", "REFUND_PENDING"}:
        return {"payment_attempt_id": attempt.public_id, "status": attempt.status, "qr_url": attempt.provider_qr_url}
    return _refresh_payment(db, attempt)


@router.post("/payments/webhook")
async def payment_webhook(request: Request, x_razorpay_signature: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    raw_body = await request.body()
    if not verify_webhook_signature(raw_body, x_razorpay_signature):
        raise HTTPException(400, "Webhook signature is invalid")
    try:
        event = json.loads(raw_body)
    except ValueError as exc:
        raise HTTPException(400, "Webhook payload is invalid") from exc
    event_name = event.get("event")
    payload = event.get("payload", {})
    if event_name == "payment.captured":
        entity = payload.get("payment", {}).get("entity", {})
        attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.provider_order_id == entity.get("order_id")).with_for_update())
        if attempt:
            _settle_provider_payment(db, attempt, entity)
    elif event_name == "qr_code.credited":
        qr = payload.get("qr_code", {}).get("entity", {})
        attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.provider_qr_id == qr.get("id")).with_for_update())
        if attempt:
            _refresh_payment(db, attempt)
    return {"received": True}


@router.post("/admin/orders/{order_id}/payment/collect")
def collect_cod_payment(order_id: str, body: PaymentCollectionRequest, x_admin_token: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    if not settings.admin_api_token or not x_admin_token or not secrets.compare_digest(x_admin_token, settings.admin_api_token):
        raise HTTPException(401, "Administrative authorization required")
    order = db.scalar(select(Order).where(Order.public_id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.payment_method != "COD" or order.payment_status != "PENDING" or order.status == "CANCELLED":
        raise HTTPException(409, "This order is not awaiting COD collection")
    if body.collected:
        order.payment_status = "PAID"
        attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.order_public_id == order.public_id))
        if attempt:
            attempt.status = "PAID"
            attempt.verified_at = datetime.now(timezone.utc)
        db.commit()
    return {"order_id": order.public_id, "payment_status": order.payment_status}
