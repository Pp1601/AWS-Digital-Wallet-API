import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.models import User

Headers = dict[str, str]
ANY_ID = uuid.UUID(int=0)


@pytest.fixture
def ana(user: User, auth_headers: Callable[[User], Headers]) -> Headers:
    return auth_headers(user)


@pytest.fixture
def bob(make_user: Callable[[str], User], auth_headers: Callable[[User], Headers]) -> Headers:
    return auth_headers(make_user("bob@example.com"))


def _account(client: TestClient, owner: Headers) -> str:
    return str(client.post("/accounts", headers=owner).json()["id"])


def _deposit(
    client: TestClient, owner: Headers, account_id: str, amount: int, key: str = "d1"
) -> Response:
    return client.post(
        f"/accounts/{account_id}/deposits",
        json={"amount_cents": amount},
        headers=owner | {"Idempotency-Key": key},
    )


def _transfer(
    client: TestClient, owner: Headers, from_id: str, to_id: str, amount: int
) -> Response:
    body = {"from_account_id": from_id, "to_account_id": to_id, "amount_cents": amount}
    return client.post("/transfers", json=body, headers=owner | {"Idempotency-Key": "t1"})


def _balance(client: TestClient, owner: Headers, account_id: str) -> int:
    return int(client.get(f"/accounts/{account_id}", headers=owner).json()["balance_cents"])


def _assert_not_found(response: Response) -> None:
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/accounts"),
        ("GET", f"/accounts/{ANY_ID}"),
        ("GET", f"/accounts/{ANY_ID}/statement"),
        ("POST", f"/accounts/{ANY_ID}/deposits"),
        ("POST", "/transfers"),
    ],
)
def test_routes_require_auth_401(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


def test_cannot_read_others_account_404(client: TestClient, ana: Headers, bob: Headers) -> None:
    account = _account(client, ana)

    _assert_not_found(client.get(f"/accounts/{account}", headers=bob))
    _assert_not_found(client.get(f"/accounts/{account}/statement", headers=bob))


def test_cannot_deposit_to_others_account_404(
    client: TestClient, ana: Headers, bob: Headers
) -> None:
    account = _account(client, ana)

    _assert_not_found(_deposit(client, bob, account, 100))
    assert _balance(client, ana, account) == 0


# 500 is above the balance: a stranger must get 404, not learn that funds are insufficient
@pytest.mark.parametrize("amount", [100, 500])
def test_cannot_transfer_from_others_account_404(
    client: TestClient, ana: Headers, bob: Headers, amount: int
) -> None:
    source, destination = _account(client, ana), _account(client, bob)
    _deposit(client, ana, source, 100)

    _assert_not_found(_transfer(client, bob, source, destination, amount))
    assert _balance(client, ana, source) == 100
    assert _balance(client, bob, destination) == 0


def test_can_transfer_to_others_account(client: TestClient, ana: Headers, bob: Headers) -> None:
    source, destination = _account(client, ana), _account(client, bob)
    _deposit(client, ana, source, 100)

    response = _transfer(client, ana, source, destination, 40)

    assert response.status_code == 201
    assert response.json()["from_balance_cents"] == 60
    assert _balance(client, bob, destination) == 40


def test_same_idempotency_key_different_users_no_conflict(
    client: TestClient, ana: Headers, bob: Headers
) -> None:
    first, second = _account(client, ana), _account(client, bob)

    by_ana = _deposit(client, ana, first, 100, "same-key")
    by_bob = _deposit(client, bob, second, 200, "same-key")

    assert by_ana.status_code == by_bob.status_code == 201
    assert _deposit(client, ana, first, 100, "same-key").json() == by_ana.json()
    assert _deposit(client, bob, second, 200, "same-key").json() == by_bob.json()
    assert _balance(client, ana, first) == 100
    assert _balance(client, bob, second) == 200


def test_others_replay_of_an_idempotent_deposit_404(
    client: TestClient, ana: Headers, bob: Headers
) -> None:
    account = _account(client, ana)
    stored = _deposit(client, ana, account, 100, "k")
    assert stored.status_code == 201

    replay = _deposit(client, bob, account, 100, "k")

    _assert_not_found(replay)
    assert replay.json() != stored.json()
    assert _balance(client, ana, account) == 100
