import logging
import uuid
from contextvars import ContextVar

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars

request_id: ContextVar[str] = ContextVar("request_id", default="")

CORRELATION_ID_HEADER = "X-Correlation-ID"


def get_correlation_id() -> str:
    return request_id.get() or str(uuid.uuid4())


def set_correlation_id(correlation_id: str | None = None) -> str:
    cid = correlation_id or str(uuid.uuid4())
    request_id.set(cid)
    bind_contextvars(correlation_id=cid)
    return cid


def clear_correlation_id() -> None:
    request_id.set("")
    clear_contextvars()


def configure_logging(debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.CallsiteParameterAdder(),
            structlog.processors.JSONRenderer(
                ensure_ascii=False,
                sort_keys=True,
            ),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(
        format="%(message)s",
        level=level,
    )


class CorrelationIdMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        correlation_id = None
        headers = dict(scope.get("headers", []))
        if b"x-correlation-id" in headers:
            # Never reflect arbitrary header bytes into logs/responses.
            _raw = headers[b"x-correlation-id"].decode("ascii", "ignore")[:64]
            if _raw and all(c.isalnum() or c in "-_" for c in _raw):
                correlation_id = _raw

        if not correlation_id:
            correlation_id = str(uuid.uuid4())

        set_correlation_id(correlation_id)

        async def send_with_correlation_id(message):
            if message["type"] == "http.response.start":
                headers_list = list(message.get("headers", []))
                cid = get_correlation_id()
                if cid:
                    headers_list.append((b"x-correlation-id", cid.encode()))
                message["headers"] = headers_list
            await send(message)

        await self.app(scope, receive, send_with_correlation_id)
