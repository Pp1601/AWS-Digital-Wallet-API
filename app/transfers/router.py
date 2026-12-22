from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.accounts.service import get_account
from app.auth.deps import get_current_user
from app.db import get_session
from app.errors import IdempotencyKeyRequired, error_responses
from app.idempotency import Response, hash_request, run_idempotent
from app.models import User
from app.transfers import service
from app.transfers.schemas import TransferIn, TransferOut

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post(
    "",
    status_code=201,
    response_model=TransferOut,
    responses=error_responses(400, 401, 404, 409, 422),
)
def create_transfer(
    body: TransferIn,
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
        transaction = service.transfer(
            session, user.id, body.from_account_id, body.to_account_id, body.amount_cents
        )
        result = TransferOut(
            transaction_id=transaction.id,
            type="transfer",
            amount_cents=transaction.amount_cents,
            from_balance_cents=get_account(session, body.from_account_id, user.id).balance_cents,
        )
        return 201, result.model_dump(mode="json")

    request_hash = hash_request("POST", request.url.path, body.model_dump(mode="json"))
    status, payload = run_idempotent(session, user.id, key, request_hash, action)
    session.commit()  # also for stored DomainError responses, so a replay returns them
    return JSONResponse(payload, status_code=status)
