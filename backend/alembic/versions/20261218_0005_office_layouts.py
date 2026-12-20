"""Phase 5 - 2D Office: office_layouts table

Revision ID: 20261218_0005
Revises: 20261218_0004
"""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0005"
down_revision = "20261218_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "office_layouts" not in tables:
        op.create_table(
            "office_layouts",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, unique=True, index=True),
            sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("layout", sa.Text(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )


def downgrade() -> None:
    if "office_layouts" in (sa.inspect(op.get_bind())).get_table_names():
        op.drop_table("office_layouts")