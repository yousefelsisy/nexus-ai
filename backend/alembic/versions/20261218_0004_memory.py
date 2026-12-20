"""Phase 4 Memory: memories table, FTS5 virtual table, and Task.injected_memory_ids

Revision ID: 20261218_0004
Revises: 20261218_0003
"""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0004"
down_revision = "20261218_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    # 1. Create memories table
    if "memories" not in tables:
        op.create_table(
            "memories",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=True, index=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=True, index=True),
            sa.Column("scope", sa.String(length=20), nullable=False, index=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("pinned", sa.Boolean(), default=False, nullable=False),
            sa.Column("archived", sa.Boolean(), default=False, nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("source", sa.String(length=20), nullable=False, default="manual"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # 2. Add injected_memory_ids column to tasks table
    if "tasks" in tables:
        cols = {c["name"] for c in insp.get_columns("tasks")}
        if "injected_memory_ids" not in cols:
            op.add_column(
                "tasks",
                sa.Column("injected_memory_ids", sa.Text(), nullable=True)
            )

    # 3. Standalone FTS5 table keyed by memory_id (UUID text cannot be an
    #    FTS5 rowid, so external-content mode does not work here).
    from app.memory.fts import FTS_DDL
    for ddl in FTS_DDL:
        op.execute(ddl)

def downgrade() -> None:
    # Drop triggers first
    try:
        op.execute("DROP TRIGGER IF EXISTS memories_ad")
    except Exception:
        pass
    try:
        op.execute("DROP TRIGGER IF EXISTS memories_au")
    except Exception:
        pass
    try:
        op.execute("DROP TRIGGER IF EXISTS memories_ai")
    except Exception:
        pass

    # Drop FTS5 virtual table
    try:
        op.execute("DROP TABLE IF EXISTS memories_fts")
    except Exception:
        pass

    # Drop injected_memory_ids column from tasks
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "tasks" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("tasks")}
        if "injected_memory_ids" in cols:
            op.drop_column("tasks", "injected_memory_ids")

    # Drop memories table
    if "memories" in insp.get_table_names():
        op.drop_table("memories")