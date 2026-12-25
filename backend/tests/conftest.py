from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def issue_token(client: TestClient, diet: str = "veg", allergens: list[str] | None = None, budget: int | None = None, city: str = "Bengaluru") -> str:
    response = client.post("/api/eval/token", json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget})
    assert response.status_code == 200, response.text
    return response.json()["token"]

