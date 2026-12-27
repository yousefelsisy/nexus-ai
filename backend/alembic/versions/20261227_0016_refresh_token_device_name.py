"""refresh_tokens: optional app device name.

device_name is the label an app client sends at login, registration
or pairing redeem, shown in the LAN devices list instead of the OS
and browser parsed from the user agent. Display only. The packaged
app also gains the column via sync_missing_columns at startup; this
migration is for alembic-managed databases.

Revision ID: 20261227_0016
Revises: 20261226_0015
"""

import sqlalchemy as sa

from alembic import op

revision = "20261227_0016"
down_revision = "20261226_0015"
branch_labels = None
depends_on = None


def _existing_columns() -> set:
    bind = op.get_bind()
    if "refresh_tokens" not in set(sa.inspect(bind).get_table_names()):
        return set()
    return {c["name"] for c in sa.inspect(bind).get_columns("refresh_tokens")}


def upgrade() -> None:
    existing = _existing_columns()
    if existing and "device_name" not in existing:
        op.add_column(
            "refresh_tokens", sa.Column("device_name", sa.String(80), nullable=True)
        )


def downgrade() -> None:
    if "device_name" in _existing_columns():
        op.drop_column("refresh_tokens", "device_name")
