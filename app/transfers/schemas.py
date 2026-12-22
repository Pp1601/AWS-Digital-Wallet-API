from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

# cents per operation; strict: 10.5 and "100" are rejected, not coerced
Amount = Annotated[int, Field(strict=True, ge=1, le=100_000_000)]


class TransferIn(BaseModel):
    from_account_id: UUID
    to_account_id: UUID
    amount_cents: Amount


class TransferOut(BaseModel):
    transaction_id: int
    type: Literal["transfer"]
    amount_cents: int
    from_balance_cents: int
