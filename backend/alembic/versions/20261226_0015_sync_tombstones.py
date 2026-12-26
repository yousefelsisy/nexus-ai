"""Device-sync deletion tombstones.

The sync change feed is derived from live rows, so hard deletes need a
tombstone row to reach incremental clients as ``<entity>.deleted``
events. The packaged app also gains this table via create_all() at
startup; this migration is for alembic-managed databases.

Revision ID: 20261226_0015
Revises: 20261226_0014
"""

import sqlalchemy as sa

from alembic import op

revision = "20261226_0015"
down_revision = "20261226_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "sync_tombstones" in set(sa.inspect(bind).get_table_names()):
        return
    op.create_table(
        "sync_tombstones",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("company_id", sa.String(36), nullable=False),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
    )
    for column in ("company_id", "entity_type", "entity_id", "user_id", "deleted_at"):
        op.create_index(f"ix_sync_tombstones_{column}", "sync_tombstones", [column])


def downgrade() -> None:
    bind = op.get_bind()
    if "sync_tombstones" in set(sa.inspect(bind).get_table_names()):
        op.drop_table("sync_tombstones")
