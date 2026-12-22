import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AccountNotFound
from app.models import Account, LedgerEntry, Transaction


def create_account(session: Session) -> Account:
    account = Account(balance_cents=0)
    session.add(account)
    session.flush()
    return account


def get_account(session: Session, account_id: uuid.UUID) -> Account:
    account = session.get(Account, account_id)
    if account is None:
        raise AccountNotFound()
    return account


def deposit(session: Session, account_id: uuid.UUID, amount_cents: int) -> Transaction:
    # populate_existing: an already loaded Account would otherwise keep its pre-lock balance
    account = session.scalar(
        select(Account)
        .where(Account.id == account_id)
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
