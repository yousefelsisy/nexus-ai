"""Phase 9 - Per-employee skills and MCP extensions

Revision ID: 20261219_0009
Revises: 20261219_0008
"""
from alembic import op
import sqlalchemy as sa

revision = "20261219_0009"
down_revision = "20261219_0008"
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

    # =====================
    # 1. Add employee_id, discovered_tools, health_status, last_checked_at to mcp_servers
    # =====================
    if "mcp_servers" in tables:
        if not has_column("mcp_servers", "employee_id"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.add_column(
                    sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id", name="fk_mcp_servers_employee"), nullable=True)
                )
        if not has_column("mcp_servers", "discovered_tools"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.add_column(
                    sa.Column("discovered_tools", sa.Text(), nullable=True)
                )
        if not has_column("mcp_servers", "health_status"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.add_column(
                    sa.Column("health_status", sa.String(length=20), nullable=False, server_default="unknown")
                )
        if not has_column("mcp_servers", "last_checked_at"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.add_column(
                    sa.Column("last_checked_at", sa.DateTime(), nullable=True)
                )

    # =====================
    # 2. Create skills table
    # =====================
    if "skills" not in tables:
        op.create_table(
            "skills",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=True, index=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True, index=True),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("display_name", sa.String(length=255), nullable=True),
            sa.Column("description", sa.Text, nullable=True),
            sa.Column("instructions", sa.Text, nullable=True),
            sa.Column("source", sa.String(length=50), nullable=False),
            sa.Column("source_url", sa.String(length=500), nullable=True),
            sa.Column("version", sa.String(length=50), nullable=False, server_default="1.0.0"),
            sa.Column("vetting_status", sa.String(length=20), nullable=False, server_default="ok"),
            sa.Column("vetting_report", sa.Text, nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )
        # Create unique index for name per company
        op.create_index(
            "uq_skills_name_company",
            "skills",
            ["name", "company_id"],
            unique=True,
            postgresql_where=sa.text("company_id IS NOT NULL"),
        )

    # =====================
    # 3. Create employee_skills table
    # =====================
    if "employee_skills" not in tables:
        op.create_table(
            "employee_skills",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("skill_id", sa.String(length=36), sa.ForeignKey("skills.id"), nullable=False),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("assigned_by", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),
        )

    # =====================
    # 4. Create skill_usages table
    # =====================
    if "skill_usages" not in tables:
        op.create_table(
            "skill_usages",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("employee_id", sa.String(length=36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("skill_id", sa.String(length=36), sa.ForeignKey("skills.id"), nullable=False),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=True, index=True),
            sa.Column("context", sa.String(length=20), nullable=False),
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
    # 1. Drop skill_usages table
    # =====================
    if "skill_usages" in tables:
        op.drop_table("skill_usages")

    # =====================
    # 2. Drop employee_skills table
    # =====================
    if "employee_skills" in tables:
        op.drop_table("employee_skills")

    # =====================
    # 3. Drop skills table
    # =====================
    if "skills" in tables:
        op.drop_table("skills")

    # =====================
    # 4. Remove columns from mcp_servers
    # =====================
    if "mcp_servers" in tables:
        if has_column("mcp_servers", "last_checked_at"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.drop_column("last_checked_at")
        if has_column("mcp_servers", "health_status"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.drop_column("health_status")
        if has_column("mcp_servers", "discovered_tools"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.drop_column("discovered_tools")
        if has_column("mcp_servers", "employee_id"):
            with op.batch_alter_table("mcp_servers") as batch_op:
                batch_op.drop_column("employee_id")