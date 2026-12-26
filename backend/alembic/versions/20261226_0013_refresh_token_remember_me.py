"""refresh_tokens: "Remember me" session choice.

remember_me records the login/register choice on the device session:
True = long refresh session, False = short session-only login. Nullable
with no default so pre-existing sessions stay NULL (= legacy long
session); rotation preserves the choice and enforces the lifetime as
an absolute cap. The packaged app also gains the column via
sync_missing_columns at startup; this migration is for
alembic-managed databases.

Revision ID: 20261226_0013
Revises: 20261226_0012
"""

import sqlalchemy as sa

from alembic import op

revision = "20261226_0013"
down_revision = "20261226_0012"
branch_labels = None
depends_on = None


def _existing_columns() -> set:
    bind = op.get_bind()
    if "refresh_tokens" not in set(sa.inspect(bind).get_table_names()):
        return set()
    return {c["name"] for c in sa.inspect(bind).get_columns("refresh_tokens")}


def upgrade() -> None:
    existing = _existing_columns()
    if existing and "remember_me" not in existing:
        op.add_column(
            "refresh_tokens", sa.Column("remember_me", sa.Boolean(), nullable=True)
        )


def downgrade() -> None:
    if "remember_me" in _existing_columns():
        op.drop_column("refresh_tokens", "remember_me")
