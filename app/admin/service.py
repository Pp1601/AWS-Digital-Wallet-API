import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Account, Transaction


def list_accounts(session: Session, limit: int, before_id: uuid.UUID | None) -> Sequence[Account]:
    # ids are random UUIDs: the order means nothing, but it is stable enough to paginate
    query = select(Account).order_by(Account.id.desc()).limit(limit)
    if before_id is not None:
        query = query.where(Account.id < before_id)
    return session.scalars(query).all()


def list_transactions(
    session: Session,
    type: str | None,
    account_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    limit: int,
    before_id: int | None,
) -> Sequence[Transaction]:
    # shortcut: no index on account or date, add them when this scan gets slow
    query = select(Transaction).order_by(Transaction.id.desc()).limit(limit)
    if type is not None:
        query = query.where(Transaction.type == type)
    if account_id is not None:
        query = query.where(
            or_(Transaction.from_account_id == account_id, Transaction.to_account_id == account_id)
        )
    if start is not None:
        query = query.where(Transaction.created_at >= start)
    if end is not None:
        query = query.where(Transaction.created_at < end)
    if before_id is not None:
        query = query.where(Transaction.id < before_id)
    return session.scalars(query).all()
