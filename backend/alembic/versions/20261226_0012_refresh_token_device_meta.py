"""refresh_tokens: device-session metadata for the LAN devices list.

ip_address / user_agent / last_seen_at are captured at login, pairing
and refresh rotation; disconnected_at is stamped by an explicit device
disconnect (or token-theft mass revoke) and kills the linked access
token via its sid claim. All nullable: pre-existing sessions have no
metadata. The packaged app also gains these via sync_missing_columns
at startup; this migration is for alembic-managed databases.

Revision ID: 20261226_0012
Revises: 20261225_0011
"""

import sqlalchemy as sa

from alembic import op

revision = "20261226_0012"
down_revision = "20261225_0011"
branch_labels = None
depends_on = None

_COLUMNS = {
    "ip_address": sa.Column("ip_address", sa.String(64), nullable=True),
    "user_agent": sa.Column("user_agent", sa.String(512), nullable=True),
    "last_seen_at": sa.Column("last_seen_at", sa.DateTime(), nullable=True),
    "disconnected_at": sa.Column("disconnected_at", sa.DateTime(), nullable=True),
}


def _existing_columns() -> set:
    bind = op.get_bind()
    if "refresh_tokens" not in set(sa.inspect(bind).get_table_names()):
        return set()
    return {c["name"] for c in sa.inspect(bind).get_columns("refresh_tokens")}


def upgrade() -> None:
    existing = _existing_columns()
    if not existing:
        return
    for name, column in _COLUMNS.items():
        if name not in existing:
            op.add_column("refresh_tokens", column)


def downgrade() -> None:
    existing = _existing_columns()
    for name in _COLUMNS:
        if name in existing:
            op.drop_column("refresh_tokens", name)
