import threading
import time
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.errors import IdempotencyConflict, InsufficientFunds
from app.idempotency import hash_request, run_idempotent
from app.models import Account, User

HASH = hash_request("POST", "/deposits", {"amount_cents": 100})


def test_hash_request_ignores_key_order() -> None:
    assert hash_request("POST", "/x", {"a": 1, "b": 2}) == hash_request(
        "POST", "/x", {"b": 2, "a": 1}
    )
    assert hash_request("POST", "/x", {"a": 1}) != hash_request("POST", "/x", {"a": 2})


def test_same_key_same_body_returns_stored_response(db_session: Session, user: User) -> None:
    calls = []

    def action() -> tuple[int, dict[str, Any]]:
        calls.append(1)
        return 201, {"id": 1}

    first = run_idempotent(db_session, user.id, "k1", HASH, action)
    db_session.commit()
    second = run_idempotent(db_session, user.id, "k1", HASH, action)

    assert first == second == (201, {"id": 1})
    assert len(calls) == 1


def test_same_key_different_body_conflict_409(db_session: Session, user: User) -> None:
    run_idempotent(db_session, user.id, "k1", HASH, lambda: (201, {}))
    db_session.commit()
    other = hash_request("POST", "/deposits", {"amount_cents": 999})

    with pytest.raises(IdempotencyConflict) as exc_info:
        run_idempotent(db_session, user.id, "k1", other, lambda: (201, {}))
    assert exc_info.value.status == 409


def test_domain_error_response_is_stored_and_replayed(db_session: Session, user: User) -> None:
    calls = []

    def action() -> tuple[int, dict[str, Any]]:
        calls.append(1)
        db_session.add(Account(owner_id=user.id, balance_cents=0))
        db_session.flush()  # a partial write the savepoint rollback must undo
        raise InsufficientFunds()

    first = run_idempotent(db_session, user.id, "k1", HASH, action)
    db_session.commit()
    second = run_idempotent(db_session, user.id, "k1", HASH, action)

    expected = (422, {"error": {"code": "insufficient_funds", "message": "Insufficient funds"}})
    assert first == second == expected
    assert len(calls) == 1
    assert db_session.scalar(select(func.count()).select_from(Account)) == 0


def test_parallel_same_key_runs_once(user: User) -> None:
    user_id = user.id
    barrier = threading.Barrier(2, timeout=30)
    lock = threading.Lock()
    calls = 0
    results: list[tuple[int, dict[str, Any]]] = []

    def action() -> tuple[int, dict[str, Any]]:
        nonlocal calls
        time.sleep(0.2)
        with lock:
            calls += 1
        return 201, {"id": 1}

    def worker() -> None:
        with SessionLocal() as session:
            barrier.wait()
            result = run_idempotent(session, user_id, "k1", HASH, action)
            session.commit()
        with lock:
            results.append(result)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert calls == 1
    assert len(results) == 2
    assert results[0] == results[1] == (201, {"id": 1})
