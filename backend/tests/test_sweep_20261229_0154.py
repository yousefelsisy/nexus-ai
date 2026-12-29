"""Regressions from the 2026-12-29 01:54 real-use backend sweep.

Moving a board card while another request deleted it returned 500:
the PATCH committed, the concurrent DELETE removed the row, and the
post-commit ``session.refresh(card)`` raised SQLAlchemy
``InvalidRequestError: Could not refresh instance ...``. The earlier
StaleDataError handler covers the flush-time variant of this race;
the refresh-time variant now maps to the same 404. Other
InvalidRequestErrors stay 500 so real bugs are not masked.
"""

import asyncio
import json as _json

from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm.exc import ObjectDeletedError

from app.errors import deleted_row_exception_handler


def _run(exc):
    resp = asyncio.run(deleted_row_exception_handler(None, exc))
    return resp.status_code, _json.loads(resp.body)


def test_refresh_after_concurrent_delete_is_404_not_500():
    status, body = _run(
        InvalidRequestError("Could not refresh instance '<BoardCard at 0x0>'")
    )
    assert status == 404
    assert body["error"]["code"] == "not_found"


def test_object_deleted_error_is_404_not_500():
    status, body = _run(ObjectDeletedError(None, None))
    assert status == 404
    assert body["error"]["code"] == "not_found"


def test_other_invalid_request_error_stays_500():
    status, body = _run(InvalidRequestError("some unrelated misuse"))
    assert status == 500
    assert body["error"]["code"] == "internal_error"


def test_handler_registered_on_app():
    from app.main import app

    assert app.exception_handlers.get(InvalidRequestError) is (
        deleted_row_exception_handler
    )
