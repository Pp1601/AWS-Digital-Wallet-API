import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.usefixtures("authenticated")


def _account(client: TestClient) -> str:
    return str(client.post("/accounts").json()["id"])


def _deposit(client: TestClient, account_id: str, amount: int, key: str) -> None:
    response = client.post(
        f"/accounts/{account_id}/deposits",
        json={"amount_cents": amount},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201


def _page(client: TestClient, account_id: str, **params: int) -> dict[str, Any]:
    response = client.get(f"/accounts/{account_id}/statement", params=params)
    assert response.status_code == 200
    return dict(response.json())


def test_statement_newest_first(client: TestClient) -> None:
    source, destination = _account(client), _account(client)
    _deposit(client, source, 1_000, "d1")
    body = {"from_account_id": source, "to_account_id": destination, "amount_cents": 300}
    assert client.post("/transfers", json=body, headers={"Idempotency-Key": "t1"}).is_success
    _deposit(client, source, 50, "d2")

    page = _page(client, source)

    items = page["items"]
    ids = [item["id"] for item in items]
    assert ids == sorted(set(ids), reverse=True)
    assert [(i["type"], i["amount_cents"], i["transaction_id"]) for i in items] == [
        ("deposit", 50, 3),
        ("transfer", -300, 2),
        ("deposit", 1_000, 1),
    ]
    assert all(item["created_at"] for item in items)
    assert page["next_before_id"] is None
    assert [i["amount_cents"] for i in _page(client, destination)["items"]] == [300]


def test_statement_pagination_no_gaps_or_dups(client: TestClient) -> None:
    account = _account(client)
    for n in range(25):
        _deposit(client, account, 100, f"d{n}")
    original = [item["id"] for item in _page(client, account, limit=100)["items"]]
    assert len(original) == 25

    pages = [_page(client, account, limit=10)]
    _deposit(client, account, 999, "late")
    while pages[-1]["next_before_id"] is not None:
        cursor = pages[-1]["next_before_id"]
        pages.append(_page(client, account, limit=10, before_id=cursor))

    assert [len(page["items"]) for page in pages] == [10, 10, 5]
    assert [item["id"] for page in pages for item in page["items"]] == original


def test_statement_limit_bounds_422(client: TestClient) -> None:
    account = _account(client)
    for limit in (0, 101):
        response = client.get(f"/accounts/{account}/statement", params={"limit": limit})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_statement_unknown_account_404(client: TestClient) -> None:
    response = client.get(f"/accounts/{uuid.uuid4()}/statement")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"


def test_statement_before_id_above_bigint_422(client: TestClient) -> None:
    account = _account(client)

    response = client.get(f"/accounts/{account}/statement", params={"before_id": 2**63})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
