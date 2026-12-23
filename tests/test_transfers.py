import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response as HttpResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts import service as accounts
from app.db import SessionLocal
from app.idempotency import Response, hash_request, run_idempotent
from app.models import Account, LedgerEntry, User
from app.transfers.service import transfer

pytestmark = pytest.mark.usefixtures("authenticated")


def _account_with(session: Session, owner_id: uuid.UUID, balance: int) -> uuid.UUID:
    account = accounts.create_account(session, owner_id)
    if balance:
        accounts.deposit(session, account.id, owner_id, balance)
    session.commit()
    return account.id


def _transfer(
    client: TestClient, from_id: object, to_id: object, amount: int, key: str = "t1"
) -> HttpResponse:
    body = {"from_account_id": str(from_id), "to_account_id": str(to_id), "amount_cents": amount}
    return client.post("/transfers", json=body, headers={"Idempotency-Key": key})


def _balances(*ids: uuid.UUID) -> list[int]:
    with SessionLocal() as session:
        return [session.get_one(Account, account_id).balance_cents for account_id in ids]


def _ledger_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(LedgerEntry)) or 0


def assert_ledger_matches_balance(session: Session) -> None:
    ledger = (
        select(func.coalesce(func.sum(LedgerEntry.amount_cents), 0))
        .where(LedgerEntry.account_id == Account.id)
        .scalar_subquery()
    )
    rows = session.execute(select(Account.id, Account.balance_cents, ledger)).all()
    assert rows
    for account_id, balance, ledger_sum in rows:
        assert balance == ledger_sum, account_id


def _transfer_in_thread(
    barrier: threading.Barrier,
    owner_id: uuid.UUID,
    from_id: uuid.UUID,
    to_id: uuid.UUID,
    amount: int,
    key: str,
) -> Response:
    """Same path as the router, minus HTTP: own session, run_idempotent, commit."""
    with SessionLocal() as session:

        def action() -> Response:
            transaction = transfer(session, owner_id, from_id, to_id, amount)
            return 201, {"transaction_id": transaction.id}

        body = {"from_account_id": str(from_id), "to_account_id": str(to_id), "amount": amount}
        barrier.wait()
        result = run_idempotent(
            session, owner_id, key, hash_request("POST", "/transfers", body), action
        )
        session.commit()
        return result


def test_transfer_moves_money(client: TestClient, db_session: Session, user: User) -> None:
    source, destination = (
        _account_with(db_session, user.id, 1_000),
        _account_with(db_session, user.id, 0),
    )

    response = _transfer(client, source, destination, 300)

    assert response.status_code == 201
    assert response.json() == {
        "transaction_id": 2,  # 1 is the setup deposit
        "type": "transfer",
        "amount_cents": 300,
        "from_balance_cents": 700,
    }
    assert _balances(source, destination) == [700, 300]
    entries = db_session.execute(
        select(LedgerEntry.account_id, LedgerEntry.amount_cents).where(
            LedgerEntry.transaction_id == 2
        )
    ).all()
    assert sorted(entries, key=lambda e: e[1]) == [(source, -300), (destination, 300)]


def test_transfer_insufficient_funds_422_and_nothing_written(
    client: TestClient, db_session: Session, user: User
) -> None:
    source, destination = (
        _account_with(db_session, user.id, 100),
        _account_with(db_session, user.id, 0),
    )
    entries_before = _ledger_count(db_session)

    response = _transfer(client, source, destination, 101)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "insufficient_funds"
    assert _balances(source, destination) == [100, 0]
    assert _ledger_count(db_session) == entries_before


def test_transfer_same_account_400(client: TestClient, db_session: Session, user: User) -> None:
    account = _account_with(db_session, user.id, 1_000)

    response = _transfer(client, account, account, 100)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "same_account"
    assert _balances(account) == [1_000]


def test_transfer_unknown_destination_404(
    client: TestClient, db_session: Session, user: User
) -> None:
    source = _account_with(db_session, user.id, 1_000)

    response = _transfer(client, source, uuid.uuid4(), 100)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"
    assert _balances(source) == [1_000]


def test_transfer_unknown_source_404(client: TestClient, db_session: Session, user: User) -> None:
    destination = _account_with(db_session, user.id, 0)

    response = _transfer(client, uuid.uuid4(), destination, 100)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"
    assert _balances(destination) == [0]


def test_transfer_replay_does_not_double(
    client: TestClient, db_session: Session, user: User
) -> None:
    source, destination = (
        _account_with(db_session, user.id, 1_000),
        _account_with(db_session, user.id, 0),
    )

    first = _transfer(client, source, destination, 300)
    replay = _transfer(client, source, destination, 300)

    assert first.status_code == replay.status_code == 201
    assert first.json() == replay.json()
    assert _balances(source, destination) == [700, 300]


def test_concurrent_transfers_never_negative(db_session: Session, user: User) -> None:
    source, destination = (
        _account_with(db_session, user.id, 1_000),
        _account_with(db_session, user.id, 0),
    )
    owner_id = user.id
    barrier = threading.Barrier(50, timeout=30)

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(
            pool.map(
                lambda i: _transfer_in_thread(barrier, owner_id, source, destination, 100, f"c{i}"),
                range(50),
            )
        )

    statuses = [status for status, _ in results]
    codes = [body["error"]["code"] for status, body in results if status != 201]
    assert statuses.count(201) == 10
    assert codes == ["insufficient_funds"] * 40
    assert _balances(source, destination) == [0, 1_000]
    assert_ledger_matches_balance(db_session)


def test_crossed_transfers_no_deadlock(db_session: Session, user: User) -> None:
    a, b = _account_with(db_session, user.id, 10_000), _account_with(db_session, user.id, 10_000)
    owner_id = user.id
    barrier = threading.Barrier(40, timeout=30)
    results: list[Response] = []
    errors: list[BaseException] = []

    def run(from_id: uuid.UUID, to_id: uuid.UUID, key: str) -> None:
        try:
            results.append(_transfer_in_thread(barrier, owner_id, from_id, to_id, 100, key))
        except BaseException as exc:  # a deadlock surfaces as psycopg DeadlockDetected
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(a, b, f"ab{i}")) for i in range(20)]
    threads += [threading.Thread(target=run, args=(b, a, f"ba{i}")) for i in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not [thread for thread in threads if thread.is_alive()]
    assert errors == []
    assert [status for status, _ in results] == [201] * 40
    assert sum(_balances(a, b)) == 20_000
    assert_ledger_matches_balance(db_session)


def test_ledger_matches_balance(client: TestClient, db_session: Session, user: User) -> None:
    a, b, c = (_account_with(db_session, user.id, amount) for amount in (5_000, 2_000, 0))
    _transfer(client, a, b, 1_500, "m1")
    _transfer(client, b, c, 3_000, "m2")
    _transfer(client, c, a, 4_000, "m3")  # insufficient: nothing written
    _transfer(client, c, a, 1_000, "m4")

    assert _balances(a, b, c) == [4_500, 500, 2_000]
    assert_ledger_matches_balance(db_session)


def test_transfer_requires_idempotency_key_400(
    client: TestClient, db_session: Session, user: User
) -> None:
    source, destination = (
        _account_with(db_session, user.id, 1_000),
        _account_with(db_session, user.id, 0),
    )
    body = {"from_account_id": str(source), "to_account_id": str(destination), "amount_cents": 1}

    response = client.post("/transfers", json=body)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "idempotency_key_required"
    assert _balances(source, destination) == [1_000, 0]
