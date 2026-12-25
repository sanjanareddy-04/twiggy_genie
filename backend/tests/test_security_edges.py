from uuid import uuid4

from fastapi.testclient import TestClient

from app.genie import _extract_requested_allergens, _is_explicit_confirmation, _is_explicit_high_value_approval
from app.mcp_server import mcp
from app.database import SessionLocal
from app.dietary import dish_is_safe
from app.models import Dish, User
from app.import_data import imported_counts
from tests.conftest import issue_token


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_exactly_eight_mcp_tools() -> None:
    names = {tool.name for tool in mcp._tool_manager.list_tools()}
    assert names == {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}


def test_real_dataset_import_counts_and_zero_spice_preserved() -> None:
    with SessionLocal() as db:
        assert imported_counts(db) == (120, 3000)
        zero_spice = db.get(Dish, "D0013")
        assert zero_spice is not None
        assert zero_spice.spice_level == 0


def test_requested_filter_cannot_relax_profile_diet() -> None:
    with SessionLocal() as db:
        user = User(id=-998, email="unit-veg@example.invalid", full_name="test", password_hash="x", city="Bengaluru", diet="veg", allergens="")
        nonveg = db.query(Dish).filter(Dish.veg_type == "nonveg").first()
        assert nonveg is not None
        assert not dish_is_safe(nonveg, user, diet_override="nonveg")


def test_genie_requires_explicit_confirmation_phrases() -> None:
    assert _is_explicit_confirmation("Yes, place it!")
    assert not _is_explicit_confirmation("That looks good, but make it two")
    assert _is_explicit_high_value_approval("Approve order above â‚¹2,000")
    assert not _is_explicit_high_value_approval("yes")


def test_genie_extracts_and_retains_conversation_allergens() -> None:
    assert _extract_requested_allergens(["No peanuts please", "Actually avoid soy too"]) == {"peanut", "soy"}
    assert _extract_requested_allergens(["I am not allergic to peanuts"]) == set()


def test_new_user_cannot_preview_without_delivery_address(client: TestClient) -> None:
    response = client.post("/api/auth/signup", json={"email": f"twiggy-test-{uuid4().hex}@example.com", "password": "this-is-a-test-password", "full_name": "Test User", "city": "Bengaluru", "diet": "veg", "allergens": []})
    assert response.status_code == 201
    user_token = response.json()["token"]
    assert client.post("/api/cart/items", headers=headers(user_token), json={"dish_id": "D0005", "quantity": 1}).status_code == 201
    preview = client.post("/api/orders/preview", headers=headers(user_token), json={})
    assert preview.status_code == 422
    assert "address" in preview.json()["detail"].lower()


def test_order_lifecycle_transitions_are_forward_only(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.commerce.settings.admin_api_token", "test-admin-secret")
    token = issue_token(client, budget=500)
    headers_with_user = headers(token)
    assert client.post("/api/cart/items", headers=headers_with_user, json={"dish_id": "D0001", "quantity": 1}).status_code == 201
    address = client.post("/api/users/me/addresses", headers=headers_with_user, json={"label": "Home", "line1": "Test Road", "city": "Bengaluru", "lat": 13.04, "lng": 77.61, "is_default": True})
    assert address.status_code == 201
    preview = client.post("/api/orders/preview", headers=headers_with_user, json={}).json()
    payment = client.post("/api/payments/initiate", headers=headers_with_user, json={"confirmation_id": preview["confirmation_id"], "method": "COD"})
    assert payment.status_code == 200
    order = client.post("/api/orders", headers=headers_with_user, json={"confirmation_id": preview["confirmation_id"], "payment_attempt_id": payment.json()["payment_attempt_id"]}).json()
    assert order["status"] == "PLACED"
    progression = ["ACCEPTED", "PREPARING", "FOOD_READY", "OUT_FOR_DELIVERY", "DELIVERED"]
    for expected in progression:
        response = client.post(f"/api/admin/orders/{order['order_id']}/advance", headers={"X-Admin-Token": "test-admin-secret"})
        assert response.status_code == 200
        assert response.json()["status"] == expected
    assert client.post(f"/api/admin/orders/{order['order_id']}/advance", headers={"X-Admin-Token": "test-admin-secret"}).status_code == 409


def test_suggestions_and_group_ordering(client: TestClient) -> None:
    token = issue_token(client)
    h = headers(token)
    suggestions = client.get("/api/suggestions?weather=rain", headers=h)
    assert suggestions.status_code == 200
    assert suggestions.json()["picks"]
    created = client.post("/api/groups", headers=h, json={"name": "Test Feast"})
    assert created.status_code == 201
    group_id = created.json()["group_id"]
    joined = client.post(f"/api/groups/{group_id}/join", headers=h)
    assert joined.status_code == 200
    view = client.get(f"/api/groups/{group_id}", headers=h)
    assert view.status_code == 200
    assert view.json()["member_count"] == 1




