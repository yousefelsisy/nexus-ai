"""UX bundle: actionable notifications + task model provenance.

notifications.data/action hold JSON text (structured payload + primary
in-app action). tasks.provider_connection_id/provider_model_id record
the model a run actually used so usage can be grouped per model
honestly; pre-existing tasks stay NULL (= unknown, never backfilled
from the employee's current model). The packaged app also gains these
columns via sync_missing_columns at startup; this migration is for
alembic-managed databases.

Revision ID: 20261226_0014
Revises: 20261226_0013
"""

import sqlalchemy as sa

from alembic import op

revision = "20261226_0014"
down_revision = "20261226_0013"
branch_labels = None
depends_on = None

_COLUMNS = {
    "notifications": [
        sa.Column("data", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("action", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    ],
    "tasks": [
        # No FK: provenance must survive provider deletion.
        sa.Column("provider_connection_id", sa.String(36), nullable=True),
        sa.Column("provider_model_id", sa.String(255), nullable=True),
    ],
}


def _existing_columns(table: str) -> set:
    bind = op.get_bind()
    if table not in set(sa.inspect(bind).get_table_names()):
        return set()
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    for table, columns in _COLUMNS.items():
        existing = _existing_columns(table)
        if not existing:
            continue
        for column in columns:
            if column.name not in existing:
                op.add_column(table, column)


def downgrade() -> None:
    for table, columns in _COLUMNS.items():
        existing = _existing_columns(table)
        for column in columns:
            if column.name in existing:
                op.drop_column(table, column.name)
