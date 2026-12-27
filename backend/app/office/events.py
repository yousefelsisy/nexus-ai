"""Events: In-process pub/sub for SSE events."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Optional

import structlog

logger = structlog.get_logger()


class EventPublisher:
    """Simple in-process event publisher for SSE events.

    This is a simple pub/sub mechanism using asyncio.Queue with consumers.
    In a production system, this would likely be Redis-backed for multi-instance
    deployment, but for local-first single-host use, in-process is sufficient.
    """

    _instance: Optional["EventPublisher"] = None

    def __init__(self):
        self._subscribers: dict[str, list[asyncio.Queue]] = {}
        self._layout_version_cache: dict[str, int] = {}

    @classmethod
    async def get_instance(cls) -> "EventPublisher":
        # Single-process local app: no lock needed (a class-level asyncio.Lock
        # binds to the first event loop and hangs under other loops/tests).
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def subscribe(self, event_type: str) -> asyncio.Queue:
        """Subscribe to an event type. Returns a queue that will receive events."""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        # Bounded: SSE consumers poll the DB and never drain this
        # queue, so an unbounded queue leaks one event per publish.
        queue = asyncio.Queue(maxsize=64)
        self._subscribers[event_type].append(queue)
        return queue

    def unsubscribe(self, event_type: str, queue: asyncio.Queue) -> None:
        """Unsubscribe a queue from an event type."""
        if event_type in self._subscribers and queue in self._subscribers[event_type]:
            self._subscribers[event_type].remove(queue)

    async def publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish an event to all subscribers of the given event type."""
        event = {
            "type": event_type,
            "data": data,
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }

        if event_type in self._subscribers:
            for queue in self._subscribers[event_type][:]:
                if queue.full():
                    with __import__("contextlib").suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                queue.put_nowait(event)

    async def publish_layout_updated(self, company_id: str, layout_version: int) -> None:
        """Publish a layout_updated event."""
        await self.publish(
            "layout_updated",
            {
                "company_id": company_id,
                "layout_version": layout_version,
            },
        )

    async def publish_presence_changed(self, company_id: str, employee_id: str) -> None:
        """Publish a presence_changed event."""
        await self.publish(
            "presence_changed",
            {
                "company_id": company_id,
                "employee_id": employee_id,
            },
        )

    async def update_layout_version(self, company_id: str, version: int) -> None:
        """Update the cached layout version for a company."""
        self._layout_version_cache[company_id] = version


async def notify_layout_update(company_id: str, version: int) -> None:
    """Notify subscribers about a layout update."""
    publisher = await EventPublisher.get_instance()
    await publisher.update_layout_version(company_id, version)
    await publisher.publish_layout_updated(company_id, version)
    logger.info("layout_update_notified", company_id=company_id, version=version)


async def notify_presence_change(company_id: str, employee_id: str) -> None:
    """Notify subscribers about a presence change."""
    publisher = await EventPublisher.get_instance()
    await publisher.publish_presence_changed(company_id, employee_id)
    logger.info("presence_notified", company_id=company_id, employee_id=employee_id)
