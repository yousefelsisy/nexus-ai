from typing import Any, Optional

from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse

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
    details: Optional[dict] = None

    def __init__(
        self,
        message: str | None = None,
        details: Optional[dict] = None,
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
    details: Optional[dict[str, Any]] = None,
) -> dict:
    return {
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

    # Convert 401 HTTPExceptions to unauthenticated error code
    if exc.status_code == 401:
        return JSONResponse(
            status_code=401,
            content=error_response(
                status_code=401,
                code=ErrorCodes.UNAUTHENTICATED,
                message=exc.detail or "Not authenticated",
            ),
        )

    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(
            status_code=exc.status_code,
            code=ErrorCodes.INTERNAL_ERROR,
            message=exc.detail or "An unexpected error occurred",
        ),
    )


def add_exception_handlers(app):
    app.add_exception_handler(NexusException, nexus_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)