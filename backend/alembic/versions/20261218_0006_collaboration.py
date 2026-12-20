"""Phase 6 Batch 1 - Collaboration: company_memberships, company_invites, membership_events

Revision ID: 20261218_0006
Revises: 20261218_0005
"""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0006"
down_revision = "20261218_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    # 1. company_memberships
    if "company_memberships" not in tables:
        op.create_table(
            "company_memberships",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("role", sa.String(length=20), nullable=False, server_default="member"),
            sa.Column("invited_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.UniqueConstraint("company_id", "user_id", name="uq_company_membership_company_user"),
        )

    # 2. company_invites
    if "company_invites" not in tables:
        op.create_table(
            "company_invites",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("code_hash", sa.String(length=64), nullable=False, unique=True, index=True),
            sa.Column("role", sa.String(length=20), nullable=False, server_default="member"),
            sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("max_uses", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("use_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("revoked", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )

    # 3. membership_events
    if "membership_events" not in tables:
        op.create_table(
            "membership_events",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False, index=True),
            sa.Column("actor_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("target_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("event_type", sa.String(length=50), nullable=False, index=True),
            sa.Column("detail", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )
        # Composite index for common queries
        op.create_index(
            "ix_membership_events_company_created",
            "membership_events",
            ["company_id", "created_at"],
        )

    # 4. Backfill owner memberships from companies table
    # Insert owner membership for each company where owner_user_id exists
    # and doesn't already have a membership row
    if "companies" in tables and "company_memberships" in tables:
        # Use raw SQL for the backfill since it's data manipulation
        conn = op.get_bind()
        conn.execute(sa.text("""
            INSERT INTO company_memberships (id, company_id, user_id, role, invited_by, created_at, updated_at)
            SELECT
                lower(hex(randomblob(16))) as id,
                c.id as company_id,
                c.owner_user_id as user_id,
                'owner' as role,
                NULL as invited_by,
                c.created_at,
                c.updated_at
            FROM companies c
            WHERE c.owner_user_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM company_memberships cm
                WHERE cm.company_id = c.id AND cm.user_id = c.owner_user_id
            )
        """))


def downgrade() -> None:
    # Drop tables in reverse order (respecting foreign keys)
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "membership_events" in tables:
        op.drop_table("membership_events")

    if "company_invites" in tables:
        op.drop_table("company_invites")

    if "company_memberships" in tables:
        op.drop_table("company_memberships")