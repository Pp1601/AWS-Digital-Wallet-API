import hashlib
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.errors import DomainError, IdempotencyConflict
from app.models import IdempotencyRecord

Response = tuple[int, dict[str, Any]]


def hash_request(method: str, path: str, body: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"method": method, "path": path, "body": body}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def run_idempotent(
    session: Session, key: str, request_hash: str, action: Callable[[], Response]
) -> Response:
    """Run action once per key. Never commits: the record lives in the caller's transaction."""
    # a concurrent INSERT of the same key blocks here until the other transaction ends
    inserted = session.scalar(
        insert(IdempotencyRecord)
        .values(key=key, request_hash=request_hash)
        .on_conflict_do_nothing(index_elements=["key"])
        .returning(IdempotencyRecord.key)
    )
    if inserted is None:
        record = session.get_one(IdempotencyRecord, key, populate_existing=True)
        if record.request_hash != request_hash:
            raise IdempotencyConflict()
        assert record.status_code is not None and record.response_body is not None
        return record.status_code, record.response_body

    try:
        # on error the savepoint drops the action's partial writes but keeps the record
        with session.begin_nested():
            status, body = action()
    except DomainError as exc:
        status, body = exc.status, {"error": {"code": exc.code, "message": exc.message}}

    record = session.get_one(IdempotencyRecord, key)
    record.status_code, record.response_body = status, body
    session.flush()
    return status, body
