import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.usefixtures("authenticated")


def test_create_account_starts_at_zero(client: TestClient) -> None:
    response = client.post("/accounts")

    assert response.status_code == 201
    created = response.json()
    assert created.keys() == {"id", "balance_cents", "created_at"}
    assert created["balance_cents"] == 0
    uuid.UUID(created["id"])
    datetime.fromisoformat(created["created_at"])
    # persisted, not just returned
    fetched = client.get(f"/accounts/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created


def test_get_unknown_account_404(client: TestClient) -> None:
    response = client.get(f"/accounts/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "account_not_found", "message": "Account not found"}
    }


def test_get_invalid_uuid_422(client: TestClient) -> None:
    response = client.get("/accounts/not-a-uuid")

    assert response.status_code == 422
    body = response.json()
    assert body.keys() == {"error"}
    assert body["error"]["code"] == "validation_error"
    assert "account_id" in body["error"]["message"]
    assert body["error"]["details"][0]["loc"] == ["path", "account_id"]
