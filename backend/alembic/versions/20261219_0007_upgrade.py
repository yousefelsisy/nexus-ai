"""Phase 7 - Org structure, boards, hiring

Revision ID: 20261219_0007
Revises: 20261218_0006
"""
from alembic import op
import sqlalchemy as sa

revision = "20261219_0007"
down_revision = "20261218_0006"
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
    # 1. departments table
    # =====================
    if "departments" not in tables:
        op.create_table(
            "departments",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("color", sa.String(length=7), nullable=True),
            sa.Column("head_employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # =====================
    # 2. board_cards table
    # =====================
    if "board_cards" not in tables:
        op.create_table(
            "board_cards",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("board", sa.String(length=20), nullable=False, index=True),
            sa.Column("column", sa.String(length=50), nullable=False, index=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("body", sa.Text(), nullable=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=True, index=True),
            sa.Column("memory_id", sa.String(length=36), sa.ForeignKey("memories.id"), nullable=True, index=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("position", sa.Integer(), default=0, nullable=False),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # =====================
    # 3. hiring_requests table
    # =====================
    if "hiring_requests" not in tables:
        op.create_table(
            "hiring_requests",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("requested_by_employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("role_needed", sa.String(length=255), nullable=False),
            sa.Column("department_id", sa.String(length=36), nullable=True, index=True),
            sa.Column("justification", sa.Text(), nullable=True),
            sa.Column("proposed_name", sa.String(length=255), nullable=True),
            sa.Column("proposed_system_prompt", sa.Text(), nullable=True),
            sa.Column("proposed_rank", sa.String(length=50), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="open", index=True),
            sa.Column("approved_employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # =====================
    # 4. employees: add new columns (batch mode for SQLite FKs)
    # =====================
    if "employees" in tables:
        # Use batch_alter_table for SQLite compatibility with FKs
        with op.batch_alter_table("employees") as batch_op:
            # department_id FK
            if not has_column("employees", "department_id"):
                batch_op.add_column(sa.Column("department_id", sa.String(length=36), nullable=True))
            if not has_fk("employees", "fk_employees_department_id"):
                batch_op.create_foreign_key("fk_employees_department_id", "departments", ["department_id"], ["id"])

            # rank
            if not has_column("employees", "rank"):
                batch_op.add_column(sa.Column("rank", sa.String(length=50), nullable=False, server_default="member"))

            # manager_id FK (self-referential)
            if not has_column("employees", "manager_id"):
                batch_op.add_column(sa.Column("manager_id", sa.String(length=36), nullable=True))
            if not has_fk("employees", "fk_employees_manager_id"):
                batch_op.create_foreign_key("fk_employees_manager_id", "employees", ["manager_id"], ["id"])

            # memory_scopes (JSON text list)
            if not has_column("employees", "memory_scopes"):
                batch_op.add_column(sa.Column("memory_scopes", sa.Text(), nullable=False, server_default='["company","employee","task"]'))

            # task_scope
            if not has_column("employees", "task_scope"):
                batch_op.add_column(sa.Column("task_scope", sa.String(length=20), nullable=False, server_default="own"))

            # assigner_id FK (self-referential)
            if not has_column("employees", "assigner_id"):
                batch_op.add_column(sa.Column("assigner_id", sa.String(length=36), nullable=True))
            if not has_fk("employees", "fk_employees_assigner_id"):
                batch_op.create_foreign_key("fk_employees_assigner_id", "employees", ["assigner_id"], ["id"])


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

    # Helper: check if FK exists
    def has_fk(table: str, fk_name: str) -> bool:
        if table not in tables:
            return False
        fks = insp.get_foreign_keys(table)
        return any(fk["name"] == fk_name for fk in fks)

    # =====================
    # 1. Remove columns from employees (batch mode)
    # =====================
    if "employees" in tables:
        with op.batch_alter_table("employees") as batch_op:
            # Drop FKs first
            if has_fk("employees", "fk_employees_assigner_id"):
                batch_op.drop_constraint("fk_employees_assigner_id", type_="foreignkey")
            if has_fk("employees", "fk_employees_manager_id"):
                batch_op.drop_constraint("fk_employees_manager_id", type_="foreignkey")
            if has_fk("employees", "fk_employees_department_id"):
                batch_op.drop_constraint("fk_employees_department_id", type_="foreignkey")

            # Drop columns
            if has_column("employees", "assigner_id"):
                batch_op.drop_column("assigner_id")
            if has_column("employees", "task_scope"):
                batch_op.drop_column("task_scope")
            if has_column("employees", "memory_scopes"):
                batch_op.drop_column("memory_scopes")
            if has_column("employees", "manager_id"):
                batch_op.drop_column("manager_id")
            if has_column("employees", "rank"):
                batch_op.drop_column("rank")
            if has_column("employees", "department_id"):
                batch_op.drop_column("department_id")

    # =====================
    # 2. Drop hiring_requests
    # =====================
    if "hiring_requests" in tables:
        op.drop_table("hiring_requests")

    # =====================
    # 3. Drop board_cards
    # =====================
    if "board_cards" in tables:
        op.drop_table("board_cards")

    # =====================
    # 4. Drop departments
    # =====================
    if "departments" in tables:
        op.drop_table("departments")