import uuid

from sqlalchemy.orm import Session

from app.errors import AccountNotFound
from app.models import Account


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
