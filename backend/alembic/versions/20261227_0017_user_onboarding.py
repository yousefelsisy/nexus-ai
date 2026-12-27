"""users: per-account Getting Started (onboarding) state.

onboarding_status/path/step/used_before/completed_at persist the
wizard state per account (app/account_state.py) instead of
device-local storage: an existing account is never re-shown the
wizard on a new device, and only the first-ever account may take
the returning/restore path. Existing rows stay NULL, which the
backend reads as "predates the feature = already onboarded".
Registration stamps new accounts explicitly. The packaged app
also gains the columns via sync_missing_columns at startup; this
migration is for alembic-managed databases.

Revision ID: 20261227_0017
Revises: 20261227_0016
"""

import sqlalchemy as sa

from alembic import op

revision = "20261227_0017"
down_revision = "20261227_0016"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("onboarding_status", sa.String(20)),
    ("onboarding_path", sa.String(20)),
    ("onboarding_step", sa.Integer()),
    ("onboarding_used_before", sa.Boolean()),
    ("onboarding_completed_at", sa.DateTime()),
)


def _existing_columns() -> set:
    bind = op.get_bind()
    if "users" not in set(sa.inspect(bind).get_table_names()):
        return set()
    return {c["name"] for c in sa.inspect(bind).get_columns("users")}


def upgrade() -> None:
    existing = _existing_columns()
    if not existing:
        return
    for name, type_ in _COLUMNS:
        if name not in existing:
            op.add_column("users", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    for name, _type in reversed(_COLUMNS):
        if name in existing:
            op.drop_column("users", name)
