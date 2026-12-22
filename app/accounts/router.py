import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.accounts import service
from app.accounts.schemas import AccountOut
from app.db import get_session
from app.models import Account

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("", status_code=201, response_model=AccountOut)
def create_account(session: Annotated[Session, Depends(get_session)]) -> Account:
    account = service.create_account(session)
    session.commit()
    return account


@router.get("/{account_id}", response_model=AccountOut)
def get_account(
    account_id: uuid.UUID, session: Annotated[Session, Depends(get_session)]
) -> Account:
    return service.get_account(session, account_id)
