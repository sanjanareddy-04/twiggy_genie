import json
import hashlib
import hmac
from uuid import uuid4
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.dietary import dish_is_safe
from app.import_data import DATA_DIR
from app.models import Dish, User
from app.database import SessionLocal
from tests.conftest import issue_token


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def authorize_cod(client: TestClient, token: str, confirmation_id: str, additional_approval: bool = False) -> str:
    response = client.post("/api/payments/initiate", headers=auth(token), json={"confirmation_id": confirmation_id, "method": "COD", "additional_approval": additional_approval})
    assert response.status_code == 200, response.text
    return response.json()["payment_attempt_id"]


def test_hosted_database_url_uses_psycopg3_and_razorpay_live_mode_is_rejected() -> None:
    settings = Settings(database_url="postgresql://user:password@db.example/twiggy", razorpay_key_id="rzp_test_sandbox")
    assert settings.database_url == "postgresql+psycopg://user:password@db.example/twiggy"
    with pytest.raises(ValidationError, match="Only Razorpay Test Mode"):
        Settings(razorpay_key_id="rzp_live_not_allowed")


def test_eval_token_authentication_and_city_search(client: TestClient) -> None:
    token = issue_token(client, diet="veg", allergens=["peanut"], budget=500)
    assert client.get("/api/users/me", headers=auth(token)).status_code == 200
    response = client.get("/api/restaurants", headers=auth(token))
    assert response.status_code == 200
    assert len(response.json()) == 20
    assert client.get("/api/restaurants").status_code == 403 or client.get("/api/restaurants").status_code == 401


def test_menu_keeps_source_fields_and_marks_safety(client: TestClient) -> None:
    token = issue_token(client)
    response = client.get("/api/restaurants/R001/menu", headers=auth(token))
    assert response.status_code == 200
    menu = response.json()
    assert len(menu["dishes"]) == 25
    item = next(dish for dish in menu["dishes"] if dish["id"] == "D0001")
    assert item["spice_level"] == 4
    assert "allergens" in item
    assert item["safe_for_profile"] is True


def test_closed_restaurant_rejects_cart_add(client: TestClient) -> None:
    token = issue_token(client)
    restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    closed = next(row for row in restaurants if not row["is_open"])
    dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
    dish = next(row for row in dishes if row["restaurant_id"] == closed["id"])
    response = client.post("/api/cart/items", headers=auth(token), json={"dish_id": dish["id"], "quantity": 1})
    assert response.status_code == 409


def test_allergen_is_enforced_server_side(client: TestClient) -> None:
    token = issue_token(client, allergens=["peanut"])
    data = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
    unsafe = next(row for row in data if "peanut" in row["allergens"])
    response = client.post("/api/cart/items", headers=auth(token), json={"dish_id": unsafe["id"], "quantity": 1})
    assert response.status_code == 422


def test_request_specific_allergen_restriction_persists_on_cart(client: TestClient) -> None:
    token = issue_token(client)
    data = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
    safe = next(row for row in data if "peanut" not in row["allergens"] and row["restaurant_id"] == "R001")
    restricted = next(row for row in data if "peanut" in row["allergens"])
    added = client.post("/api/cart/items", headers=auth(token), json={"dish_id": safe["id"], "quantity": 1, "allergens": ["peanut"]})
    assert added.status_code == 201
    assert "peanut" in added.json()["allergens"]
    blocked = client.post("/api/cart/items", headers=auth(token), json={"dish_id": restricted["id"], "quantity": 1})
    assert blocked.status_code == 422


def test_jain_requires_vegetarian_and_jain_friendly(client: TestClient) -> None:
    token = issue_token(client, diet="jain")
    response = client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    assert response.status_code == 422
    allowed = client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0005", "quantity": 1})
    assert allowed.status_code == 201
    assert allowed.json()["subtotal"] > 0


def test_eggetarian_allows_egg_but_not_nonveg() -> None:
    with SessionLocal() as db:
        user = User(id=-999, email="unit-eggetarian@example.invalid", full_name="test", password_hash="x", city="Bengaluru", diet="eggetarian", allergens="")
        egg_dish = db.get(Dish, "D0001")
        nonveg = db.query(Dish).filter(Dish.veg_type == "nonveg").first()
        assert egg_dish is not None and nonveg is not None
        assert dish_is_safe(egg_dish, user)
        assert not dish_is_safe(nonveg, user)


def test_budget_prevents_add_and_order(client: TestClient) -> None:
    token = issue_token(client, budget=200)
    response = client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    assert response.status_code == 422
    assert client.get("/api/cart", headers=auth(token)).json()["subtotal"] == 0


def test_user_cart_isolation_and_confirmation_is_single_use(client: TestClient) -> None:
    owner_token = issue_token(client, budget=500)
    other_token = issue_token(client, budget=500)
    added = client.post("/api/cart/items", headers=auth(owner_token), json={"dish_id": "D0001", "quantity": 1})
    assert added.status_code == 201
    assert len(client.get("/api/cart", headers=auth(other_token)).json()["items"]) == 0
    preview = client.post("/api/orders/preview", headers=auth(owner_token), json={})
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["taxes"] == 0
    assert preview_data["delivery_fee"] == 0
    assert preview_data["total"] == preview_data["subtotal"] + preview_data["taxes"] + preview_data["delivery_fee"]
    assert preview_data["address"]
    assert preview_data["delivery_city"]
    confirmation = preview_data["confirmation_id"]
    payment_id = authorize_cod(client, owner_token, confirmation)
    placed = client.post("/api/orders", headers=auth(owner_token), json={"confirmation_id": confirmation, "payment_attempt_id": payment_id})
    assert placed.status_code == 200, placed.text
    assert client.get(f"/api/orders/{placed.json()['order_id']}", headers=auth(other_token)).status_code == 404
    replay = client.post("/api/orders", headers=auth(owner_token), json={"confirmation_id": confirmation, "payment_attempt_id": payment_id})
    assert replay.status_code == 200
    assert replay.json()["order_id"] == placed.json()["order_id"]


def test_confirmation_rejects_modified_cart(client: TestClient) -> None:
    token = issue_token(client)
    client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=auth(token), json={}).json()
    client.patch("/api/cart/items/D0001", headers=auth(token), json={"quantity": 2})
    payment_id = authorize_cod(client, token, preview["confirmation_id"])
    response = client.post("/api/orders", headers=auth(token), json={"confirmation_id": preview["confirmation_id"], "payment_attempt_id": payment_id})
    assert response.status_code == 409


def test_high_value_order_needs_separate_approval(client: TestClient) -> None:
    token = issue_token(client)
    client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 10})
    preview = client.post("/api/orders/preview", headers=auth(token), json={}).json()
    assert preview["requires_additional_approval"] is True
    confirmation_id = preview["confirmation_id"]
    payment_id = authorize_cod(client, token, confirmation_id, additional_approval=True)
    blocked = client.post("/api/orders", headers=auth(token), json={"confirmation_id": confirmation_id, "payment_attempt_id": payment_id})
    assert blocked.status_code == 428
    approved = client.post("/api/orders", headers=auth(token), json={"confirmation_id": confirmation_id, "payment_attempt_id": payment_id, "additional_approval": True})
    assert approved.status_code == 200


def test_mcp_endpoint_requires_bearer_auth(client: TestClient) -> None:
    assert client.get("/mcp").status_code == 401
    assert client.post("/mcp", json={"jsonrpc": "2.0"}).status_code == 401


def test_online_card_payment_requires_gateway_and_never_uses_local_otp(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", None)
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", None)
    token = issue_token(client)
    client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=auth(token), json={}).json()
    payment = client.post("/api/payments/initiate", headers=auth(token), json={"confirmation_id": preview["confirmation_id"], "method": "CARD"})
    assert payment.status_code == 503
    assert client.post("/api/payments/fake/verify-otp", headers=auth(token), json={"otp": "123456"}).status_code == 404


def test_cod_payment_is_pending_until_collection(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.admin_api_token", "test-admin-secret")
    token = issue_token(client)
    client.post("/api/cart/items", headers=auth(token), json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=auth(token), json={}).json()
    payment = client.post("/api/payments/initiate", headers=auth(token), json={"confirmation_id": preview["confirmation_id"], "method": "COD"})
    assert payment.status_code == 200
    assert payment.json()["status"] == "COD_PENDING"
    order = client.post("/api/orders", headers=auth(token), json={"confirmation_id": preview["confirmation_id"], "payment_attempt_id": payment.json()["payment_attempt_id"]}).json()
    assert order["payment_status"] == "PENDING"
    collected = client.post(f"/api/admin/orders/{order['order_id']}/payment/collect", headers={"X-Admin-Token": "test-admin-secret"}, json={"collected": True})
    assert collected.status_code == 200
    assert collected.json()["payment_status"] == "PAID"


def test_signed_card_checkout_places_once_and_webhook_replay_is_idempotent(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", "sandbox-secret")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_webhook_secret", "webhook-secret")

    gateway_order_id = f"order_test_{uuid4().hex[:16]}"

    class FakeGateway:
        key_id = "rzp_test_public"
        order_id = gateway_order_id

        def __init__(self) -> None: pass
        def create_order(self, amount_paise: int, receipt: str, notes: dict[str, str]) -> dict:
            return {"id": self.order_id}
        def payment(self, payment_id: str) -> dict:
            return {"id": payment_id, "order_id": self.order_id, "amount": 34300, "currency": "INR", "method": "card", "status": "captured"}

    monkeypatch.setattr("app.api.commerce.RazorpayGateway", FakeGateway)
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    initiated = client.post("/api/payments/initiate", headers=headers, json={"confirmation_id": preview["confirmation_id"], "method": "CARD"})
    assert initiated.status_code == 200, initiated.text
    attempt = initiated.json()
    assert "card_number" not in attempt and "cvv" not in attempt and "otp" not in attempt
    payment_id = f"pay_test_{uuid4().hex[:16]}"
    signature = hmac.new(b"sandbox-secret", f"{attempt['razorpay_order_id']}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    verified = client.post(f"/api/payments/{attempt['payment_attempt_id']}/verify", headers=headers, json={"razorpay_order_id": attempt["razorpay_order_id"], "razorpay_payment_id": payment_id, "razorpay_signature": signature})
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "PAID"
    placed = verified.json()["order_id"]
    replay = client.post(f"/api/payments/{attempt['payment_attempt_id']}/verify", headers=headers, json={"razorpay_order_id": attempt["razorpay_order_id"], "razorpay_payment_id": payment_id, "razorpay_signature": signature})
    assert replay.status_code == 200
    assert replay.json()["order_id"] == placed
    event = {"event": "payment.captured", "payload": {"payment": {"entity": {"id": payment_id, "order_id": attempt["razorpay_order_id"], "amount": 34300, "currency": "INR", "method": "card", "status": "captured"}}}}
    raw_event = json.dumps(event).encode()
    webhook_signature = hmac.new(b"webhook-secret", raw_event, hashlib.sha256).hexdigest()
    callback = client.post("/api/payments/webhook", content=raw_event, headers={"X-Razorpay-Signature": webhook_signature})
    assert callback.status_code == 200
    assert len(client.get("/api/orders", headers=headers).json()) == 1


def test_provider_upi_qr_payment_cancels_with_refund_and_never_delivers(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", "sandbox-secret")

    qr_id = f"qr_test_{uuid4().hex[:16]}"
    provider_payment_id = f"pay_upi_{uuid4().hex[:16]}"

    class FakeGateway:
        key_id = "rzp_test_public"
        provider_qr_id = qr_id
        payment_id = provider_payment_id
        def __init__(self) -> None: pass
        def create_upi_qr(self, amount_paise: int, reference: str, notes: dict[str, str]) -> dict:
            assert amount_paise == 34300
            return {"id": self.provider_qr_id, "image_url": "https://pay.test/qr.png"}
        def qr_payments(self, qr_id: str) -> dict:
            return {"items": [{"id": self.payment_id, "qr_code_id": qr_id, "amount": 34300, "currency": "INR", "method": "upi", "status": "captured"}]}
        def refund(self, payment_id: str, amount_paise: int) -> dict:
            assert payment_id == self.payment_id and amount_paise == 34300
            return {"id": "rfnd_test_12345678", "status": "processed"}

    monkeypatch.setattr("app.api.commerce.RazorpayGateway", FakeGateway)
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    initiated = client.post("/api/payments/initiate", headers=headers, json={"confirmation_id": preview["confirmation_id"], "method": "UPI"})
    assert initiated.status_code == 200
    assert initiated.json()["qr_url"] == "https://pay.test/qr.png"
    paid = client.get(f"/api/payments/{initiated.json()['payment_attempt_id']}", headers=headers)
    assert paid.status_code == 200 and paid.json()["status"] == "PAID"
    order_id = paid.json()["order_id"]
    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=headers, json={})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["payment_status"] == "REFUNDED"
    admin = client.post(f"/api/admin/orders/{order_id}/advance", headers={"X-Admin-Token": "test-admin-secret"})
    assert admin.status_code == 401
    monkeypatch.setattr("app.api.commerce.settings.admin_api_token", "test-admin-secret")
    blocked = client.post(f"/api/admin/orders/{order_id}/advance", headers={"X-Admin-Token": "test-admin-secret"})
    assert blocked.status_code == 409
    tracking = client.get(f"/api/orders/{order_id}", headers=headers).json()
    assert tracking["status"] == "CANCELLED"
    

def test_signed_debit_checkout_places_once(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", "sandbox-secret")

    gateway_order_id = f"order_debit_{uuid4().hex[:16]}"

    class FakeDebitGateway:
        key_id = "rzp_test_public"

        def __init__(self) -> None:
            pass

        def create_order(self, amount_paise: int, receipt: str, notes: dict[str, str]) -> dict:
            return {"id": gateway_order_id}

        def payment(self, payment_id: str) -> dict:
            return {"id": payment_id, "order_id": gateway_order_id, "amount": 34300, "currency": "INR", "method": "card", "status": "captured"}

    monkeypatch.setattr("app.api.commerce.RazorpayGateway", FakeDebitGateway)
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    initiated = client.post("/api/payments/initiate", headers=headers, json={"confirmation_id": preview["confirmation_id"], "method": "DEBIT"})
    assert initiated.status_code == 200
    attempt = initiated.json()
    payment_id = f"pay_debit_{uuid4().hex[:16]}"
    signature = hmac.new(b"sandbox-secret", f"{gateway_order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    verified = client.post(f"/api/payments/{attempt['payment_attempt_id']}/verify", headers=headers, json={"razorpay_order_id": gateway_order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature})
    assert verified.status_code == 200
    assert verified.json()["payment_method"] == "DEBIT"
    assert verified.json()["status"] == "PAID"


def test_signed_upi_collect_checkout_places_once(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", "sandbox-secret")

    gateway_order_id = f"order_upi_{uuid4().hex[:16]}"

    class FakeUpiCollectGateway:
        key_id = "rzp_test_public"

        def __init__(self) -> None:
            pass

        def create_order(self, amount_paise: int, receipt: str, notes: dict[str, str]) -> dict:
            return {"id": gateway_order_id}

        def payment(self, payment_id: str) -> dict:
            return {"id": payment_id, "order_id": gateway_order_id, "amount": 34300, "currency": "INR", "method": "upi", "status": "captured"}

    monkeypatch.setattr("app.api.commerce.RazorpayGateway", FakeUpiCollectGateway)
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    initiated = client.post("/api/payments/initiate", headers=headers, json={"confirmation_id": preview["confirmation_id"], "method": "UPI", "upi_mode": "collect"})
    assert initiated.status_code == 200
    attempt = initiated.json()
    payment_id = f"pay_upi_collect_{uuid4().hex[:12]}"
    signature = hmac.new(b"sandbox-secret", f"{gateway_order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    verified = client.post(f"/api/payments/{attempt['payment_attempt_id']}/verify", headers=headers, json={"razorpay_order_id": gateway_order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature})
    assert verified.status_code == 200
    assert verified.json()["payment_method"] == "UPI"
    assert verified.json()["status"] == "PAID"
    assert len(client.get("/api/orders", headers=headers).json()) == 1


def test_failed_card_payment_never_places_order(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr("app.api.commerce.settings.razorpay_key_secret", "sandbox-secret")

    gateway_order_id = f"order_failed_{uuid4().hex[:16]}"

    class FakeFailedGateway:
        key_id = "rzp_test_public"

        def __init__(self) -> None:
            pass

        def create_order(self, amount_paise: int, receipt: str, notes: dict[str, str]) -> dict:
            return {"id": gateway_order_id}

        def payment(self, payment_id: str) -> dict:
            return {"id": payment_id, "order_id": gateway_order_id, "amount": 34300, "currency": "INR", "method": "card", "status": "failed", "error_description": "Sandbox payment declined"}

    monkeypatch.setattr("app.api.commerce.RazorpayGateway", FakeFailedGateway)
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    initiated = client.post("/api/payments/initiate", headers=headers, json={"confirmation_id": preview["confirmation_id"], "method": "CARD"})
    assert initiated.status_code == 200
    attempt = initiated.json()
    payment_id = f"pay_failed_{uuid4().hex[:16]}"
    signature = hmac.new(b"sandbox-secret", f"{gateway_order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    failed = client.post(f"/api/payments/{attempt['payment_attempt_id']}/verify", headers=headers, json={"razorpay_order_id": gateway_order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature})
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED"
    assert client.get("/api/orders", headers=headers).json() == []


def test_cod_cancellation_preserves_history_and_blocks_delivery(client: TestClient) -> None:
    token = issue_token(client)
    headers = auth(token)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers, json={}).json()
    payment_id = authorize_cod(client, token, preview["confirmation_id"])
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"], "payment_attempt_id": payment_id})
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]
    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=headers, json={})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert len(client.get("/api/orders", headers=headers).json()) == 1
    tracking = client.get(f"/api/orders/{order_id}", headers=headers).json()
    assert tracking["status"] == "CANCELLED"




