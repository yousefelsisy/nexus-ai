"""Phase 3 tools tables: tool_grants, mcp_servers, tool_executions

Revision ID: 20261218_0003
Revises: 20261218_0002
"""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0003"
down_revision = "20261218_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "tool_grants" not in tables:
        op.create_table(
            "tool_grants",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("tool_name", sa.String(length=100), nullable=False, index=True),
            sa.Column("constraints", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    if "mcp_servers" not in tables:
        op.create_table(
            "mcp_servers",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("transport", sa.String(length=20), nullable=False),
            sa.Column("command", sa.String(length=500), nullable=True),
            sa.Column("args", sa.Text(), nullable=True),
            sa.Column("url", sa.String(length=500), nullable=True),
            sa.Column("secret_ref", sa.String(length=255), nullable=True),
            sa.Column("enabled", sa.Boolean(), default=True, nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    if "tool_executions" not in tables:
        op.create_table(
            "tool_executions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=True, index=True),
            sa.Column("tool_name", sa.String(length=100), nullable=False, index=True),
            sa.Column("args_json", sa.Text(), nullable=False),
            sa.Column("result_json", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )


def downgrade() -> None:
    # Non-destructive: Phase 3 tables are left in place.
    pass