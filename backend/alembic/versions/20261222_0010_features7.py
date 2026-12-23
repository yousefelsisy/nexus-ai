"""features7: meetings, work schedules, visual memories, notifications,
push subscriptions, simulations.

Revision ID: 20261222_0010
Revises: 20261219_0009
"""

import sqlalchemy as sa

from alembic import op

revision = "20261222_0010"
down_revision = "20261219_0009"
branch_labels = None
depends_on = None


def _ts(name):
    return sa.Column(name, sa.DateTime(), nullable=False)


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    if "meetings" not in tables:
        op.create_table(
            "meetings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("agenda", sa.Text(), nullable=False),
            sa.Column("participant_ids", sa.Text(), nullable=False),
            sa.Column("transcript", sa.Text(), nullable=False),
            sa.Column("decisions", sa.Text(), nullable=False),
            sa.Column("action_items", sa.Text(), nullable=False),
            sa.Column("status", sa.String(30), nullable=False),
            _ts("created_at"),
            _ts("updated_at"),
        )
    if "work_schedules" not in tables:
        op.create_table(
            "work_schedules",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("cron_or_time", sa.String(100), nullable=False),
            sa.Column("task_template", sa.Text(), nullable=False),
            sa.Column("employee_id", sa.String(36), sa.ForeignKey("employees.id"), nullable=False, index=True),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("last_run_date", sa.String(10), nullable=True),
            sa.Column("last_run_at", sa.DateTime(), nullable=True),
            _ts("created_at"),
            _ts("updated_at"),
        )
    if "visual_memories" not in tables:
        op.create_table(
            "visual_memories",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("caption", sa.Text(), nullable=False),
            sa.Column("employee_id", sa.String(36), sa.ForeignKey("employees.id"), nullable=True, index=True),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), nullable=True, index=True),
            sa.Column("file_name", sa.String(255), nullable=False),
            sa.Column("content_type", sa.String(50), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("storage_path", sa.String(500), nullable=False),
            _ts("created_at"),
            _ts("updated_at"),
        )
    if "notifications" not in tables:
        op.create_table(
            "notifications",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("kind", sa.String(50), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False),
            sa.Column("related_type", sa.String(50), nullable=True),
            sa.Column("related_id", sa.String(36), nullable=True),
            _ts("created_at"),
        )
    if "push_subscriptions" not in tables:
        op.create_table(
            "push_subscriptions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("endpoint", sa.Text(), nullable=False),
            sa.Column("endpoint_hash", sa.String(64), nullable=False, index=True),
            sa.Column("keys", sa.Text(), nullable=False),
            _ts("created_at"),
            _ts("updated_at"),
            sa.UniqueConstraint("company_id", "user_id", "endpoint_hash", name="uq_push_sub_company_user_endpoint"),
        )
    if "simulations" not in tables:
        op.create_table(
            "simulations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("scenario", sa.Text(), nullable=False),
            sa.Column("options", sa.Text(), nullable=False),
            sa.Column("results", sa.Text(), nullable=False),
            sa.Column("recommendation", sa.Text(), nullable=False),
            _ts("created_at"),
            _ts("updated_at"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in (
        "simulations",
        "push_subscriptions",
        "notifications",
        "visual_memories",
        "work_schedules",
        "meetings",
    ):
        if table in tables:
            op.drop_table(table)
