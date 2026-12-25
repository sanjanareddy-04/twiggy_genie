import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.dietary import dish_is_safe
from app.models import Address, Cart, CartItem, Dish, Order, OrderConfirmation, OrderEvent, OrderItem, PaymentAttempt, Restaurant, User

ORDER_STATES = ["PLACED", "ACCEPTED", "PREPARING", "FOOD_READY", "OUT_FOR_DELIVERY", "DELIVERED"]


def current_cart(db: Session, user: User, create: bool = True) -> Cart | None:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id, Cart.status == "active").options(joinedload(Cart.items)))
    if cart is None and create:
        cart = Cart(user_id=user.id, status="active")
        db.add(cart)
        db.flush()
    return cart


def cart_snapshot(db: Session, user: User) -> dict:
    cart = current_cart(db, user, create=False)
    if cart is None:
        return {"cart_id": None, "items": [], "subtotal": 0, "budget": user.default_budget}
    items = []
    subtotal = 0
    restaurant_ids = set()
    for row in cart.items:
        dish = db.get(Dish, row.dish_id)
        if dish is None:
            continue
        restaurant = db.get(Restaurant, dish.restaurant_id)
        restaurant_ids.add(dish.restaurant_id)
        line_total = dish.price * row.quantity
        subtotal += line_total
        items.append({"dish_id": dish.id, "name": dish.name, "restaurant_id": dish.restaurant_id, "restaurant": restaurant.name if restaurant else None, "unit_price": dish.price, "quantity": row.quantity, "line_total": line_total})
    return {"cart_id": cart.id, "items": items, "subtotal": subtotal, "budget": user.default_budget, "allergens": sorted(value for value in cart.additional_allergens.split(";") if value), "restaurant_ids": sorted(restaurant_ids)}


def enforce_cart_safety(db: Session, cart: Cart, user: User) -> str:
    restaurant_ids: set[str] = set()
    for row in cart.items:
        dish = db.get(Dish, row.dish_id)
        restrictions = {value for value in cart.additional_allergens.split(";") if value}
        if dish is None or not dish.is_available or not dish_is_safe(dish, user, requested_allergens=restrictions):
            raise HTTPException(409, "Cart contains an unavailable or restricted dish; remove it before ordering.")
        restaurant = db.get(Restaurant, dish.restaurant_id)
        if not restaurant or not restaurant.is_open:
            raise HTTPException(409, "A restaurant in the cart is closed and cannot accept orders.")
        restaurant_ids.add(restaurant.id)
    if len(restaurant_ids) != 1:
        raise HTTPException(409, "A cart can contain dishes from one restaurant only.")
    return next(iter(restaurant_ids))


def cart_fingerprint(db: Session, cart: Cart) -> str:
    rows = []
    for row in sorted(cart.items, key=lambda item: item.dish_id):
        dish = db.get(Dish, row.dish_id)
        rows.append((row.dish_id, row.quantity, dish.price if dish else None, bool(dish and dish.is_available)))
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    value = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_km * math.asin(min(1.0, math.sqrt(value)))


def estimate_eta(db: Session, items: list[CartItem], restaurant: Restaurant, address: Address | None) -> int:
    prep = max((db.get(Dish, item.dish_id).prep_minutes for item in items), default=0)
    if address is None:
        raise HTTPException(422, "Add a delivery address before previewing an order")
    distance = haversine_km(restaurant.lat, restaurant.lng, address.lat, address.lng)
    travel_minutes = math.ceil(distance / 25 * 60) + 5
    return prep + travel_minutes


def validate_address(db: Session, user: User, address_id: int | None) -> Address | None:
    if address_id is None:
        address = db.scalar(select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)))
        if address is None:
            raise HTTPException(422, "Add a default delivery address before previewing an order")
        return address
    address = db.get(Address, address_id)
    if not address or address.user_id != user.id:
        raise HTTPException(404, "Delivery address not found")
    return address


def preview_order(db: Session, user: User, address_id: int | None) -> dict:
    cart = current_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise HTTPException(400, "Your cart is empty")
    restaurant_id = enforce_cart_safety(db, cart, user)
    snapshot = cart_snapshot(db, user)
    subtotal = snapshot["subtotal"]
    if user.default_budget is not None and subtotal > user.default_budget:
        raise HTTPException(422, f"Cart total ₹{subtotal} exceeds your budget of ₹{user.default_budget}.")
    address = validate_address(db, user, address_id)
    restaurant = db.get(Restaurant, restaurant_id)
    eta = estimate_eta(db, cart.items, restaurant, address)
    confirmation_id = str(uuid4())
    high_value = subtotal > 2000
    confirmation = OrderConfirmation(id=confirmation_id, user_id=user.id, cart_id=cart.id, cart_fingerprint=cart_fingerprint(db, cart), total=subtotal, requires_high_value_approval=high_value, expires_at=datetime.now(timezone.utc) + timedelta(minutes=10))
    db.add(confirmation)
    db.commit()
    taxes = 0
    delivery_fee = 0
    total = subtotal + taxes + delivery_fee
    return {"confirmation_id": confirmation_id, "expires_in_seconds": 600, "requires_additional_approval": high_value, "restaurant": restaurant.name, "items": snapshot["items"], "subtotal": subtotal, "taxes": taxes, "delivery_fee": delivery_fee, "total": total, "eta_minutes": eta, "address": address.line1 if address else None, "delivery_city": address.city if address else None}


def place_order(db: Session, user: User, confirmation_id: str, address_id: int | None, additional_approval: bool = False, payment_attempt_id: str | None = None) -> dict:
    confirmation = db.scalar(select(OrderConfirmation).where(OrderConfirmation.id == confirmation_id).with_for_update())
    now = datetime.now(timezone.utc)
    if not confirmation or confirmation.user_id != user.id:
        raise HTTPException(403, "Confirmation is invalid for this user")
    if payment_attempt_id:
        prior_payment = db.scalar(select(PaymentAttempt).where(PaymentAttempt.public_id == payment_attempt_id, PaymentAttempt.user_id == user.id))
        if prior_payment and prior_payment.confirmation_id == confirmation_id and prior_payment.order_public_id:
            existing_order = db.scalar(select(Order).where(Order.public_id == prior_payment.order_public_id, Order.user_id == user.id))
            if existing_order:
                return {"order_id": existing_order.public_id, "status": existing_order.status, "total": existing_order.total, "eta_minutes": existing_order.eta_minutes, "payment_method": existing_order.payment_method, "payment_status": existing_order.payment_status}
    expires = confirmation.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if confirmation.used_at is not None or expires <= now:
        raise HTTPException(409, "Confirmation has expired or was already used; preview the order again")
    cart = db.scalar(select(Cart).where(Cart.id == confirmation.cart_id).with_for_update())
    if not cart or cart.user_id != user.id or cart.status != "active" or not cart.items:
        raise HTTPException(409, "Cart changed; preview the order again")
    restaurant_id = enforce_cart_safety(db, cart, user)
    snapshot = cart_snapshot(db, user)
    if cart_fingerprint(db, cart) != confirmation.cart_fingerprint or snapshot["subtotal"] != confirmation.total:
        raise HTTPException(409, "Cart or prices changed; preview the order again")
    if user.default_budget is not None and snapshot["subtotal"] > user.default_budget:
        raise HTTPException(422, "Cart now exceeds your budget")
    if confirmation.requires_high_value_approval and not additional_approval:
        raise HTTPException(428, "Explicit additional approval is required for orders above ₹2,000")
    address = validate_address(db, user, address_id)
    if address_id is None and address is None:
        address = validate_address(db, user, None)
    restaurant = db.get(Restaurant, restaurant_id)
    eta = estimate_eta(db, cart.items, restaurant, address)
    if not payment_attempt_id:
        raise HTTPException(428, "A completed payment attempt is required before placing the order")
    payment = db.scalar(select(PaymentAttempt).where(PaymentAttempt.public_id == payment_attempt_id).with_for_update())
    if not payment or payment.user_id != user.id:
        raise HTTPException(403, "Payment attempt is invalid for this user")
    if payment.order_public_id:
        existing_order = db.scalar(select(Order).where(Order.public_id == payment.order_public_id, Order.user_id == user.id))
        if existing_order:
            return {"order_id": existing_order.public_id, "status": existing_order.status, "total": existing_order.total, "eta_minutes": existing_order.eta_minutes}
    expected_payment_status = "COD_PENDING" if payment.method == "COD" else "PAID"
    if payment.confirmation_id != confirmation_id or payment.status != expected_payment_status:
        raise HTTPException(409, "Payment is not confirmed for this order preview")
    if payment.amount_paise != confirmation.total * 100:
        raise HTTPException(409, "Payment amount does not match the confirmed order total")
    order = Order(public_id=str(uuid4()), user_id=user.id, restaurant_id=restaurant_id, address_id=address.id if address else None, customer_name=user.full_name, customer_email=user.email, delivery_address=address.line1 if address else "", delivery_city=address.city if address else user.city, status="PLACED", payment_method=payment.method, payment_status="PENDING" if payment.method == "COD" else "PAID", subtotal=snapshot["subtotal"], delivery_fee=0, total=snapshot["subtotal"], eta_minutes=eta)
    db.add(order)
    db.flush()
    for row in cart.items:
        dish = db.get(Dish, row.dish_id)
        db.add(OrderItem(order_id=order.id, dish_id=dish.id, dish_name=dish.name, unit_price=dish.price, quantity=row.quantity))
    db.add(OrderEvent(order_id=order.id, status="PLACED"))
    confirmation.used_at = now
    cart.status = "checked_out"
    payment.order_public_id = order.public_id
    db.commit()
    return {"order_id": order.public_id, "status": order.status, "total": order.total, "eta_minutes": order.eta_minutes, "payment_method": order.payment_method, "payment_status": order.payment_status, "items": snapshot["items"]}


def order_for_user(db: Session, user: User, public_id: str) -> Order:
    order = db.scalars(select(Order).where(Order.public_id == public_id, Order.user_id == user.id).options(joinedload(Order.items), joinedload(Order.events))).unique().first()
    if order is None:
        raise HTTPException(404, "Order not found")
    return order
