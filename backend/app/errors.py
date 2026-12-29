from typing import Any

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, InvalidRequestError
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging import get_correlation_id


class ErrorCodes:
    UNAUTHENTICATED = "unauthenticated"
    PERMISSION_DENIED = "permission_denied"
    NOT_FOUND = "not_found"
    VALIDATION_FAILED = "validation_failed"
    CONFLICT = "conflict"
    DEPENDENCY_BLOCKED = "dependency_blocked"
    BUDGET_EXHAUSTED = "budget_exhausted"
    APPROVAL_REQUIRED = "approval_required"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    RATE_LIMITED = "rate_limited"
    HOST_UNAVAILABLE = "host_unavailable"
    INTERNAL_ERROR = "internal_error"


class NexusException(Exception):
    code: str
    status_code: int = 400
    message: str = "An error occurred"
    details: dict | None = None

    def __init__(
        self,
        message: str | None = None,
        details: dict | None = None,
    ):
        self.message = message or self.message
        self.details = details
        super().__init__(self.message)


class UnauthenticatedError(NexusException):
    code = ErrorCodes.UNAUTHENTICATED
    status_code = 401


class PermissionDeniedError(NexusException):
    code = ErrorCodes.PERMISSION_DENIED
    status_code = 403


class NotFoundError(NexusException):
    code = ErrorCodes.NOT_FOUND
    status_code = 404


class ValidationError(NexusException):
    code = ErrorCodes.VALIDATION_FAILED
    status_code = 422


class ConflictError(NexusException):
    code = ErrorCodes.CONFLICT
    status_code = 409


class DependencyBlockedError(NexusException):
    code = ErrorCodes.DEPENDENCY_BLOCKED
    status_code = 409


class BudgetExhaustedError(NexusException):
    code = ErrorCodes.BUDGET_EXHAUSTED
    status_code = 402


class InvalidTransitionError(NexusException):
    code = ErrorCodes.CONFLICT
    status_code = 409


class ApprovalRequiredError(NexusException):
    code = ErrorCodes.APPROVAL_REQUIRED
    status_code = 202


class ProviderUnavailableError(NexusException):
    code = ErrorCodes.PROVIDER_UNAVAILABLE
    status_code = 503


class RateLimitedError(NexusException):
    code = ErrorCodes.RATE_LIMITED
    status_code = 429


class HostUnavailableError(NexusException):
    code = ErrorCodes.HOST_UNAVAILABLE
    status_code = 503


class InternalError(NexusException):
    code = ErrorCodes.INTERNAL_ERROR
    status_code = 500


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict:
    return {
        # Mirror of error.message: most frontend api modules read
        # `error.detail` (FastAPI convention), so without this every
        # backend message degraded to a generic fallback in the UI.
        "detail": message,
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "correlation_id": get_correlation_id(),
        }
    }


async def nexus_exception_handler(request: Request, exc: NexusException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        ),
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc, NexusException):
        return await nexus_exception_handler(request, exc)

    _codes = {
        400: ErrorCodes.VALIDATION_FAILED,
        401: ErrorCodes.UNAUTHENTICATED,
        403: ErrorCodes.PERMISSION_DENIED,
        404: ErrorCodes.NOT_FOUND,
        409: ErrorCodes.CONFLICT,
        410: ErrorCodes.NOT_FOUND,
        405: ErrorCodes.VALIDATION_FAILED,
        413: ErrorCodes.VALIDATION_FAILED,
        422: ErrorCodes.VALIDATION_FAILED,
        429: ErrorCodes.RATE_LIMITED,
        503: ErrorCodes.PROVIDER_UNAVAILABLE,
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(
            status_code=exc.status_code,
            code=_codes.get(exc.status_code, ErrorCodes.INTERNAL_ERROR),
            message=exc.detail if isinstance(exc.detail, str) and exc.detail else "An unexpected error occurred",
        ),
        headers=getattr(exc, "headers", None) or {},
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Default FastAPI 422 echoes the submitted `input` back, which leaks
    # e.g. a rejected password into responses/logs. Return loc+msg only.
    errors = [
        {"loc": [str(part) for part in e.get("loc", [])], "msg": e.get("msg", "Invalid value"), "type": e.get("type")}
        for e in exc.errors()
    ]
    first = errors[0] if errors else {"loc": [], "msg": "Validation failed"}
    field = ".".join(part for part in first["loc"] if part not in ("body", "query", "path"))
    message = f"{field}: {first['msg']}" if field else first["msg"]
    return JSONResponse(
        status_code=422,
        content=error_response(
            status_code=422,
            code=ErrorCodes.VALIDATION_FAILED,
            message=message,
            details={"errors": errors},
        ),
    )


async def integrity_exception_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    # FK/unique violations (production runs PRAGMA foreign_keys=ON) are
    # conflicts, not 500s: e.g. deleting a row other rows still reference.
    # Never echo the SQL/parameters.
    return JSONResponse(
        status_code=409,
        content=error_response(
            status_code=409,
            code=ErrorCodes.CONFLICT,
            message="This item is still referenced by other data or conflicts with an existing item.",
        ),
    )


async def stale_data_exception_handler(request: Request, exc: StaleDataError) -> JSONResponse:
    # An update raced a delete of the same row (e.g. moving a board
    # card while another request deletes it): the row is gone, so
    # this is a 404, not a 500.
    return JSONResponse(
        status_code=404,
        content=error_response(
            status_code=404,
            code=ErrorCodes.NOT_FOUND,
            message="This item no longer exists; it may have just been deleted.",
        ),
    )


async def deleted_row_exception_handler(
    request: Request, exc: InvalidRequestError
) -> JSONResponse:
    # Same race as StaleDataError, one step later: the update committed,
    # a concurrent request deleted the row, and the post-commit
    # session.refresh() (or reading an expired attribute) then fails
    # with "Could not refresh instance ..." / ObjectDeletedError.
    # The row is gone, so this is a 404, not a 500. Any other
    # InvalidRequestError is a real bug and stays a 500.
    if isinstance(exc, ObjectDeletedError) or str(exc).startswith(
        "Could not refresh instance"
    ):
        return JSONResponse(
            status_code=404,
            content=error_response(
                status_code=404,
                code=ErrorCodes.NOT_FOUND,
                message="This item no longer exists; it may have just been deleted.",
            ),
        )
    return JSONResponse(
        status_code=500,
        content=error_response(
            status_code=500,
            code=ErrorCodes.INTERNAL_ERROR,
            message="Internal server error",
        ),
    )


def add_exception_handlers(app):
    app.add_exception_handler(NexusException, nexus_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    # Routing raises the Starlette class (404/405), which the FastAPI
    # subclass handler above does not catch.
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_exception_handler)
    app.add_exception_handler(StaleDataError, stale_data_exception_handler)
    app.add_exception_handler(InvalidRequestError, deleted_row_exception_handler)
