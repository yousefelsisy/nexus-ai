"""Deletion tombstones for the device-sync change feed.

The sync feed (app/ux/router.py) is derived from live rows, so a hard
delete would otherwise never reach incremental clients: they would keep
showing the deleted entity forever. Deleting a synced entity records a
tombstone in the same transaction; the feed then emits a
``<entity>.deleted`` event at ``deleted_at``.

No foreign keys on purpose: a tombstone must survive deletion of the
entity (and even of its company) to be deliverable at all. ``user_id``
is set only for per-user entities (notifications); company-wide
entities (tasks) leave it NULL.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.base import Base


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class SyncTombstone(Base):
    __tablename__ = "sync_tombstones"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    company_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, nullable=False, index=True
    )
