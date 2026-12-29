"""tool_grants: one grant per employee+tool+company.

Concurrent duplicate grant creates raced past the existence check
and inserted twin rows; every later create/execute for that
employee+tool then 500'd (MultipleResultsFound). The unique index
turns the race loser into a clean 422. The packaged app also
creates it at startup (db.sync_tool_grant_unique_index); this
migration is for alembic-managed databases. If duplicate rows
already exist the index creation is skipped -- check_grant
tolerates duplicates (earliest wins) until an admin deletes one.

Revision ID: 20261228_0018
Revises: 20261227_0017
"""

import sqlalchemy as sa

from alembic import op

revision = "20261228_0018"
down_revision = "20261227_0017"
branch_labels = None
depends_on = None

_INDEX = "uq_tool_grants_employee_tool_company"


def upgrade() -> None:
    bind = op.get_bind()
    if "tool_grants" not in set(sa.inspect(bind).get_table_names()):
        return
    existing = {i["name"] for i in sa.inspect(bind).get_indexes("tool_grants")}
    if _INDEX in existing:
        return
    try:
        op.create_index(
            _INDEX, "tool_grants", ["employee_id", "tool_name", "company_id"], unique=True
        )
    except Exception:
        pass  # duplicate rows predate the index; see module docstring


def downgrade() -> None:
    bind = op.get_bind()
    if "tool_grants" not in set(sa.inspect(bind).get_table_names()):
        return
    existing = {i["name"] for i in sa.inspect(bind).get_indexes("tool_grants")}
    if _INDEX in existing:
        op.drop_index(_INDEX, table_name="tool_grants")
