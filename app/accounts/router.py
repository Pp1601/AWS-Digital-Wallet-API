import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.accounts import service
from app.accounts.schemas import (
    AccountOut,
    DepositIn,
    DepositOut,
    StatementItem,
    StatementPage,
)
from app.auth.deps import get_current_user
from app.db import get_session
from app.errors import IdempotencyKeyRequired, error_responses
from app.idempotency import Response, hash_request, run_idempotent
from app.models import Account, User

router = APIRouter(prefix="/accounts", tags=["accounts"], responses=error_responses(401))


@router.post("", status_code=201, response_model=AccountOut)
def create_account(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
) -> Account:
    account = service.create_account(session, user.id)
    session.commit()
    return account


@router.get("/{account_id}", response_model=AccountOut, responses=error_responses(404, 422))
def get_account(
    account_id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
) -> Account:
    return service.get_account(session, account_id, user.id)


@router.get(
    "/{account_id}/statement", response_model=StatementPage, responses=error_responses(404, 422)
)
def get_statement(
    account_id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> StatementPage:
    rows = service.get_statement(session, account_id, user.id, limit, before_id)
    items = [StatementItem.model_validate(row) for row in rows]
    next_before_id = items[-1].id if len(items) == limit else None
    return StatementPage(items=items, next_before_id=next_before_id)


@router.post(
    "/{account_id}/deposits",
    status_code=201,
    response_model=DepositOut,
    responses=error_responses(400, 404, 409, 422),
)
def create_deposit(
    account_id: uuid.UUID,
    body: DepositIn,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
    key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> JSONResponse:
    if key is None:
        raise IdempotencyKeyRequired()

    def action() -> Response:
        transaction = service.deposit(session, account_id, user.id, body.amount_cents)
        result = DepositOut(
            transaction_id=transaction.id,
            type="deposit",
            amount_cents=transaction.amount_cents,
            balance_cents=service.get_account(session, account_id, user.id).balance_cents,
        )
        return 201, result.model_dump(mode="json")

    request_hash = hash_request("POST", request.url.path, body.model_dump(mode="json"))
    status, payload = run_idempotent(session, user.id, key, request_hash, action)
    session.commit()  # also for stored DomainError responses, so a replay returns them
    return JSONResponse(payload, status_code=status)
