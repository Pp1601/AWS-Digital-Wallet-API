import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.transfers.schemas import Amount


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    balance_cents: int
    created_at: datetime


class DepositIn(BaseModel):
    amount_cents: Amount


class DepositOut(BaseModel):
    transaction_id: int
    type: Literal["deposit"]
    amount_cents: int
    balance_cents: int


class StatementItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_id: int
    type: Literal["deposit", "transfer"]
    amount_cents: int
    created_at: datetime


class StatementPage(BaseModel):
    items: list[StatementItem]
    next_before_id: int | None
