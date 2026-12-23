import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts import service
from app.models import IdempotencyRecord, LedgerEntry, Transaction, User

pytestmark = pytest.mark.usefixtures("authenticated")


def _new_account(client: TestClient) -> str:
    return client.post("/accounts").json()["id"]


def _deposit(
    client: TestClient, account_id: str, amount: object, key: str | None = "k1"
) -> Response:
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(
        f"/accounts/{account_id}/deposits", json={"amount_cents": amount}, headers=headers
    )


def _balance(client: TestClient, account_id: str) -> int:
    return client.get(f"/accounts/{account_id}").json()["balance_cents"]


def test_deposit_increases_balance(client: TestClient, db_session: Session) -> None:
    account_id = _new_account(client)

    first = _deposit(client, account_id, 1_000, "k1")
    second = _deposit(client, account_id, 100_000_000, "k2")

    assert first.status_code == 201
    assert first.json() == {
        "transaction_id": 1,
        "type": "deposit",
        "amount_cents": 1_000,
        "balance_cents": 1_000,
    }
    assert second.json()["balance_cents"] == 100_001_000
    assert _balance(client, account_id) == 100_001_000
    transaction = db_session.get_one(Transaction, 1)
    assert transaction.from_account_id is None
    assert transaction.to_account_id == uuid.UUID(account_id)
    ledger_sum = select(func.sum(LedgerEntry.amount_cents)).where(
        LedgerEntry.account_id == uuid.UUID(account_id)
    )
    assert db_session.scalar(ledger_sum) == 100_001_000


def test_deposit_requires_idempotency_key_400(client: TestClient) -> None:
    account_id = _new_account(client)

    response = _deposit(client, account_id, 1_000, key=None)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "idempotency_key_required"
    assert _balance(client, account_id) == 0


def test_deposit_replay_does_not_double(client: TestClient, db_session: Session) -> None:
    account_id = _new_account(client)

    first = _deposit(client, account_id, 1_000)
    replay = _deposit(client, account_id, 1_000)

    assert first.status_code == replay.status_code == 201
    assert first.json() == replay.json()
    assert _balance(client, account_id) == 1_000
    entries = select(func.count()).where(LedgerEntry.account_id == uuid.UUID(account_id))
    assert db_session.scalar(entries) == 1


def test_deposit_same_key_different_body_409(client: TestClient) -> None:
    account_id = _new_account(client)
    _deposit(client, account_id, 1_000)

    response = _deposit(client, account_id, 2_000)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "idempotency_key_conflict"
    assert _balance(client, account_id) == 1_000


@pytest.mark.parametrize("amount", [10.5, "100", 0, -1, 100_000_001])
def test_deposit_invalid_amount_422(client: TestClient, amount: object) -> None:
    account_id = _new_account(client)

    response = _deposit(client, account_id, amount)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert _balance(client, account_id) == 0


def test_deposit_unknown_account_404(client: TestClient, db_session: Session, user: User) -> None:
    account_id = str(uuid.uuid4())

    response = _deposit(client, account_id, 1_000)
    # the stored error is committed, not rolled back with the request
    assert db_session.get_one(IdempotencyRecord, (user.id, "k1")).status_code == 404
    replay = _deposit(client, account_id, 1_000)

    assert response.status_code == replay.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"
    assert replay.json() == response.json()


def test_deposit_reads_balance_under_the_lock(
    client: TestClient, db_session: Session, user: User
) -> None:
    account_id = _new_account(client)
    # loaded before the lock, as an ownership check would do; then changed by someone else
    stale = service.get_account(db_session, uuid.UUID(account_id), user.id)
    assert stale.balance_cents == 0
    _deposit(client, account_id, 1_000)

    service.deposit(db_session, uuid.UUID(account_id), user.id, 500)
    db_session.commit()

    assert _balance(client, account_id) == 1_500


def test_parallel_deposits_are_all_counted(client: TestClient) -> None:
    account_id = _new_account(client)

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda i: _deposit(client, account_id, 100, f"p{i}"), range(20)))

    assert [response.status_code for response in responses] == [201] * 20
    assert _balance(client, account_id) == 2_000
