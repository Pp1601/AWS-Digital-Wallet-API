import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.errors import AccountNotFound
from app.models import Account, LedgerEntry, Transaction


def create_account(session: Session, owner_id: uuid.UUID) -> Account:
    account = Account(owner_id=owner_id, balance_cents=0)
    session.add(account)
    session.flush()
    return account


def get_account(session: Session, account_id: uuid.UUID, owner_id: uuid.UUID) -> Account:
    account = session.get(Account, account_id)
    # 404, not 403: do not reveal that someone else's account exists
    if account is None or account.owner_id != owner_id:
        raise AccountNotFound()
    return account


def deposit(
    session: Session, account_id: uuid.UUID, owner_id: uuid.UUID, amount_cents: int
) -> Transaction:
    # populate_existing: an already loaded Account would otherwise keep its pre-lock balance
    account = session.scalar(
        select(Account)
        .where(Account.id == account_id, Account.owner_id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if account is None:
        raise AccountNotFound()
    transaction = Transaction(type="deposit", amount_cents=amount_cents, to_account_id=account_id)
    session.add(transaction)
    session.flush()  # assigns transaction.id
    session.add(
        LedgerEntry(account_id=account_id, transaction_id=transaction.id, amount_cents=amount_cents)
    )
    account.balance_cents += amount_cents
    session.flush()
    return transaction


def get_statement(
    session: Session,
    account_id: uuid.UUID,
    owner_id: uuid.UUID,
    limit: int,
    before_id: int | None,
) -> Sequence[Row[tuple[int, int, str, int, datetime]]]:
    get_account(session, account_id, owner_id)  # 404, not an empty page
    query = (
        select(
            LedgerEntry.id,
            LedgerEntry.transaction_id,
            Transaction.type,
            LedgerEntry.amount_cents,
            LedgerEntry.created_at,
        )
        .join(Transaction, Transaction.id == LedgerEntry.transaction_id)
        .where(LedgerEntry.account_id == account_id)
        .order_by(LedgerEntry.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(LedgerEntry.id < before_id)
    return session.execute(query).all()
