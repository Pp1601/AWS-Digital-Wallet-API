import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AccountNotFound, InsufficientFunds, SameAccount
from app.models import Account, LedgerEntry, Transaction


def transfer(
    session: Session,
    owner_id: uuid.UUID,
    from_id: uuid.UUID,
    to_id: uuid.UUID,
    amount_cents: int,
) -> Transaction:
    if from_id == to_id:
        raise SameAccount()
    # both rows locked in ascending id order, so crossed transfers (A->B, B->A) cannot deadlock
    locked = session.scalars(
        select(Account)
        .where(Account.id.in_([from_id, to_id]))
        .order_by(Account.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    accounts = {account.id: account for account in locked}
    if from_id not in accounts or to_id not in accounts:
        raise AccountNotFound()
    source, destination = accounts[from_id], accounts[to_id]
    # only the source must be the caller's; checked before the balance so nothing leaks
    if source.owner_id != owner_id:
        raise AccountNotFound()
    if source.balance_cents < amount_cents:
        raise InsufficientFunds()
    transaction = Transaction(
        type="transfer", amount_cents=amount_cents, from_account_id=from_id, to_account_id=to_id
    )
    session.add(transaction)
    session.flush()  # assigns transaction.id
    session.add_all(
        [
            LedgerEntry(
                account_id=from_id, transaction_id=transaction.id, amount_cents=-amount_cents
            ),
            LedgerEntry(account_id=to_id, transaction_id=transaction.id, amount_cents=amount_cents),
        ]
    )
    source.balance_cents -= amount_cents
    destination.balance_cents += amount_cents
    session.flush()
    return transaction
