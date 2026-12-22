import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.accounts.schemas import AccountOut


class AdminAccount(AccountOut):
    owner_id: uuid.UUID


class AdminAccountPage(BaseModel):
    items: list[AdminAccount]
    next_before_id: uuid.UUID | None


class AdminTransaction(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: Literal["deposit", "transfer"]
    amount_cents: int
    from_account_id: uuid.UUID | None
    to_account_id: uuid.UUID
    created_at: datetime


class AdminTransactionPage(BaseModel):
    items: list[AdminTransaction]
    next_before_id: int | None
