"""Phase 8 - Agent actions, chat, proposals

Revision ID: 20261219_0008
Revises: 20261219_0007
"""
from alembic import op
import sqlalchemy as sa

revision = "20261219_0008"
down_revision = "20261219_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    # Helper: check if column exists
    def has_column(table: str, column: str) -> bool:
        if table not in tables:
            return False
        cols = [c["name"] for c in insp.get_columns(table)]
        return column in cols

    # Helper: check if FK exists
    def has_fk(table: str, fk_name: str) -> bool:
        if table not in tables:
            return False
        fks = insp.get_foreign_keys(table)
        return any(fk["name"] == fk_name for fk in fks)

    # Helper: check if index exists
    def has_index(table: str, index_name: str) -> bool:
        if table not in tables:
            return False
        idxs = insp.get_indexes(table)
        return any(idx["name"] == index_name for idx in idxs)

    # =====================
    # 1. Add action_permissions to employees
    # =====================
    if "employees" in tables and not has_column("employees", "action_permissions"):
        with op.batch_alter_table("employees") as batch_op:
            batch_op.add_column(
                sa.Column("action_permissions", sa.Text(), nullable=False, server_default='{}')
            )

    # =====================
    # 2. Create proposals table
    # =====================
    if "proposals" not in tables:
        op.create_table(
            "proposals",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("from_employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("current_reviewer_employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("payload", sa.Text, nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending", index=True),
            sa.Column("history", sa.Text, nullable=False, server_default="[]"),
            sa.Column("result", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("executed_at", sa.DateTime(), nullable=True),
        )

    # =====================
    # 3. Create chat_threads table
    # =====================
    if "chat_threads" not in tables:
        op.create_table(
            "chat_threads",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True, index=True),
            sa.Column("title", sa.String(length=255), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("last_message_at", sa.DateTime(), nullable=True, index=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # =====================
    # 4. Create chat_messages table
    # =====================
    if "chat_messages" not in tables:
        op.create_table(
            "chat_messages",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("thread_id", sa.String(length=36), sa.ForeignKey("chat_threads.id"), nullable=False, index=True),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("content", sa.Text, nullable=False),
            sa.Column("is_visible", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # =====================
    # 5. Create agent_action_logs table
    # =====================
    if "agent_action_logs" not in tables:
        op.create_table(
            "agent_action_logs",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("payload", sa.Text, nullable=False),
            sa.Column("outcome", sa.String(length=20), nullable=False),
            sa.Column("proposal_id", sa.String(length=36), sa.ForeignKey("proposals.id"), nullable=True, index=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    # Helper: check if column exists
    def has_column(table: str, column: str) -> bool:
        if table not in tables:
            return False
        cols = [c["name"] for c in insp.get_columns(table)]
        return column in cols

    # =====================
    # 1. Drop agent_action_logs
    # =====================
    if "agent_action_logs" in tables:
        op.drop_table("agent_action_logs")

    # =====================
    # 2. Drop chat_messages
    # =====================
    if "chat_messages" in tables:
        op.drop_table("chat_messages")

    # =====================
    # 3. Drop chat_threads
    # =====================
    if "chat_threads" in tables:
        op.drop_table("chat_threads")

    # =====================
    # 4. Drop proposals
    # =====================
    if "proposals" in tables:
        op.drop_table("proposals")

    # =====================
    # 5. Remove action_permissions from employees
    # =====================
    if "employees" in tables and has_column("employees", "action_permissions"):
        with op.batch_alter_table("employees") as batch_op:
            batch_op.drop_column("action_permissions")