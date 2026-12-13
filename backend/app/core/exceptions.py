import logging

import sentry_sdk
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.core.logging import REQUEST_ID_HEADER, request_id_var

logger = logging.getLogger("app.exceptions")


class AppError(Exception):
    """Base for every domain-level error this API raises on purpose (as
    opposed to an unhandled bug). Carries an HTTP status and a machine-
    readable `code` so the frontend can branch on error type without
    string-matching a human-readable message."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "app_error"

    def __init__(self, message: str, *, code: str | None = None):
        self.message = message
        if code:
            self.code = code
        super().__init__(message)


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class NotAuthenticatedError(AppError):
    """No valid sign-in: the token is missing, expired or not ours."""

    status_code = status.HTTP_401_UNAUTHORIZED
    code = "not_authenticated"

    def __init__(self, message: str = "Sign in to continue.", *, code: str | None = None):
        super().__init__(message, code=code)
        self.headers = {"WWW-Authenticate": "Bearer"}


class ForbiddenError(AppError):
    """Signed in, but this person may not do this in this company."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


class ConflictError(AppError):
    """A version/concurrency conflict — the same class of situation
    docs/architecture/state-machines.md names on the frontend (another
    user's update landed first). Distinct from a plain validation error so
    the frontend can render its ConflictState component specifically."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class GoneError(AppError):
    """Something that existed and no longer works, like an expired or
    replaced link."""

    status_code = status.HTTP_410_GONE
    code = "gone"


class InvalidInputError(AppError):
    """Input that is well-formed but not acceptable, such as a deadline in
    the past."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_input"


class PolicyViolationError(AppError):
    """A procurement policy check failed (e.g. a buyer trying to approve
    a PO above their authorization limit) — see the PolicyCheck contract
    in the frontend's types/ai.ts, which this mirrors."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "policy_violation"


def register_exception_handlers(app: FastAPI) -> None:
    """Every error this API returns — expected or not — comes back as
    `{"code": str, "message": str}`. A frontend integration should never
    need two different error-shape branches depending on which endpoint
    failed."""

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Logged with the request path so an on-call engineer can correlate
        # this against access logs; never leaked into the response body —
        # an unhandled exception's message may contain internals (a SQL
        # fragment, a file path) that shouldn't reach the client.
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        # A no-op unless Sentry is configured (SENTRY_DSN).
        sentry_sdk.capture_exception(exc)
        # This handler runs outside RequestIdMiddleware, so the header is
        # added here; the ID lets a user's error report be found in the logs.
        request_id = request_id_var.get()
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"code": "internal_error", "message": "An unexpected error occurred.", "requestId": request_id},
            headers={REQUEST_ID_HEADER: request_id} if request_id else None,
        )
