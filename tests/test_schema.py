import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Account, Transaction, User


def test_negative_balance_rejected_by_db(db_session: Session, user: User) -> None:
    account = Account(owner_id=user.id, balance_cents=0)
    db_session.add(account)
    db_session.commit()

    with pytest.raises(IntegrityError, match="ck_accounts_balance_non_negative"):
        db_session.execute(update(Account).where(Account.id == account.id).values(balance_cents=-1))


@pytest.mark.parametrize("amount_cents", [0, -1])
def test_non_positive_transaction_amount_rejected_by_db(
    db_session: Session, user: User, amount_cents: int
) -> None:
    account = Account(owner_id=user.id, balance_cents=0)
    db_session.add(account)
    db_session.commit()

    db_session.add(Transaction(type="deposit", amount_cents=amount_cents, to_account_id=account.id))

    with pytest.raises(IntegrityError, match="ck_transactions_amount_positive"):
        db_session.flush()
