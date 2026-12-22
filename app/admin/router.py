import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session

from app.admin import service
from app.admin.schemas import (
    AdminAccount,
    AdminAccountPage,
    AdminTransaction,
    AdminTransactionPage,
)
from app.auth.deps import require_admin
from app.db import get_session
from app.errors import error_responses

# read-only by design: only GET routes belong here
router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403, 422),
)


@router.get("/accounts", response_model=AdminAccountPage)
def list_accounts(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: uuid.UUID | None = None,
) -> AdminAccountPage:
    rows = service.list_accounts(session, limit, before_id)
    items = [AdminAccount.model_validate(row) for row in rows]
    next_before_id = items[-1].id if len(items) == limit else None
    return AdminAccountPage(items=items, next_before_id=next_before_id)


def _as_utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


@router.get("/transactions", response_model=AdminTransactionPage)
def list_transactions(
    session: Annotated[Session, Depends(get_session)],
    type: Literal["deposit", "transfer"] | None = None,
    account_id: uuid.UUID | None = None,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> AdminTransactionPage:
    start, end = _as_utc(start), _as_utc(end)
    if start and end and start >= end:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("query", "from"), "msg": "from must be before to"}]
        )
    rows = service.list_transactions(session, type, account_id, start, end, limit, before_id)
    items = [AdminTransaction.model_validate(row) for row in rows]
    next_before_id = items[-1].id if len(items) == limit else None
    return AdminTransactionPage(items=items, next_before_id=next_before_id)
