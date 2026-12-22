"""account ownership and per-user idempotency

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"


def upgrade() -> None:
    # no default on purpose: rows without an owner make this fail (reset dev databases)
    op.add_column("accounts", sa.Column("owner_id", sa.Uuid(), nullable=False))
    op.create_foreign_key("fk_accounts_owner_id", "accounts", "users", ["owner_id"], ["id"])
    op.create_index("ix_accounts_owner_id", "accounts", ["owner_id"])
    op.add_column("idempotency_records", sa.Column("user_id", sa.Uuid(), nullable=False))
    op.create_foreign_key(
        "fk_idempotency_records_user_id", "idempotency_records", "users", ["user_id"], ["id"]
    )
    op.drop_constraint("pk_idempotency_records", "idempotency_records", type_="primary")
    op.create_primary_key("pk_idempotency_records", "idempotency_records", ["user_id", "key"])


def downgrade() -> None:
    # records of different users may share a key, which the old primary key cannot hold
    op.execute("DELETE FROM idempotency_records")
    op.drop_constraint("pk_idempotency_records", "idempotency_records", type_="primary")
    op.drop_column("idempotency_records", "user_id")  # takes its foreign key with it
    op.create_primary_key("pk_idempotency_records", "idempotency_records", ["key"])
    op.drop_column("accounts", "owner_id")  # takes its index and foreign key with it
