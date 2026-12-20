"""phase2 upgrade for pre-existing databases (idempotent)

Revision ID: 20261218_0002
Revises: 20261218_0001
"""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0002"
down_revision = "20261218_0001"
branch_labels = None
depends_on = None

COLUMNS = {
    "companies": [
        ("monthly_budget_usd", sa.Float()),
        ("current_month_costs_usd", sa.Float()),
        ("total_costs_usd", sa.Float()),
    ],
    "employees": [
        ("per_task_cap_usd", sa.Float()),
        ("current_task_cost_usd", sa.Float()),
        ("total_costs_usd", sa.Float()),
    ],
    "tasks": [
        ("priority", sa.Integer()),
        ("requires_approval", sa.Boolean()),
        ("dead_letter", sa.Boolean()),
        ("prompt_tokens", sa.Integer()),
        ("completion_tokens", sa.Integer()),
        ("cost_usd", sa.Float()),
        ("estimated_cost_usd", sa.Float()),
        ("cost_estimated", sa.Boolean()),
        ("retry_count", sa.Integer()),
        ("max_retries", sa.Integer()),
        ("approval_request_id", sa.String(length=36)),
        ("approved_at", sa.DateTime()),
    ],
}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    for table, cols in COLUMNS.items():
        if table not in tables:
            continue
        existing = {c["name"] for c in insp.get_columns(table)}
        for name, type_ in cols:
            if name not in existing:
                op.add_column(table, sa.Column(name, type_, nullable=True))
    if "approval_requests" not in tables:
        op.create_table(
            "approval_requests",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=True),
            sa.Column("requested_by", sa.String(length=36), nullable=True),
            sa.Column("approval_type", sa.String(length=20), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("reviewer_note", sa.Text(), nullable=True),
            sa.Column("requested_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("reviewer_user_id", sa.String(length=36), nullable=True),
        )


def downgrade() -> None:
    # Non-destructive: Phase 2 columns/table are left in place.
    pass
