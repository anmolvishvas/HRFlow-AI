"""Typed domain errors mapped to RFC 9457 problem+json (ARCHITECTURE §13, API §2.7).

Domain code raises these exceptions; one set of handlers turns them into
responses. Responses never contain stack traces or internal details.
"""

from dataclasses import dataclass
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_BASE = "https://hrflow.app/problems/"
PROBLEM_MEDIA_TYPE = "application/problem+json"


class AppError(Exception):
    """Base class for errors that map to a problem+json response."""

    status: int = 500
    type: str = "internal-error"
    title: str = "Something went wrong"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.title)
        self.detail = detail

    @property
    def headers(self) -> dict[str, str]:
        """Extra response headers for this error."""
        return {}

    @property
    def errors(self) -> list[dict[str, str]] | None:
        """Field errors for the `errors` member, if any."""
        return None


class Unauthenticated(AppError):
    """Missing, expired, invalid or revoked credentials. Never says which (API §2.7)."""

    status, type, title = 401, "unauthenticated", "Authentication required"


@dataclass(frozen=True, slots=True)
class FieldError:
    """One invalid field: a stable `code` and a message written for end users (API §2.7)."""

    field: str
    code: str
    message: str


class ValidationError(AppError):
    """A domain-rule failure on specific fields (422 `validation-error`)."""

    status, type, title = 422, "validation-error", "Validation failed"

    def __init__(self, *field_errors: FieldError) -> None:
        super().__init__(f"{len(field_errors)} field(s) are invalid.")
        self.field_errors = field_errors

    @property
    def errors(self) -> list[dict[str, str]]:
        return [
            {"field": error.field, "code": error.code, "message": error.message}
            for error in self.field_errors
        ]


class NotFound(AppError):
    status, type, title = 404, "not-found", "Not found"


class Forbidden(AppError):
    status, type, title = 403, "forbidden", "Not allowed"


class PrivacyAckRequired(AppError):
    """The current privacy notice is not yet acknowledged (API §3.2 step 4; FR-CMP-01)."""

    status, type, title = 403, "privacy-ack-required", "Privacy notice not acknowledged"


class PasswordChangeRequired(AppError):
    """The bootstrap Super Admin has not yet replaced the temporary password (DB-14)."""

    status, type, title = 403, "password-change-required", "Password change required"


class Conflict(AppError):
    status, type, title = 409, "conflict", "Conflict"


class RateLimited(AppError):
    """Too many requests; `Retry-After` says when to try again (API §2.7, §8)."""

    status, type, title = 429, "rate-limited", "Too many requests"

    def __init__(self, retry_after_s: int) -> None:
        super().__init__()
        self.retry_after_s = max(1, retry_after_s)

    @property
    def headers(self) -> dict[str, str]:
        return {"Retry-After": str(self.retry_after_s)}


class ServiceUnavailable(AppError):
    status, type, title = 503, "service-unavailable", "Service unavailable"


_STATUS_TYPES: dict[int, tuple[str, str]] = {
    401: ("unauthenticated", "Authentication required"),
    403: ("forbidden", "Not allowed"),
    404: ("not-found", "Not found"),
    405: ("method-not-allowed", "Method not allowed"),
    409: ("conflict", "Conflict"),
    413: ("payload-too-large", "Payload too large"),
    415: ("unsupported-media-type", "Unsupported media type"),
    429: ("rate-limited", "Too many requests"),
}


def problem(
    request: Request,
    *,
    status: int,
    type_: str,
    title: str,
    detail: str | None = None,
    errors: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": PROBLEM_BASE + type_,
        "title": title,
        "status": status,
        "instance": request.url.path,
        "request_id": getattr(request.state, "request_id", None),
    }
    if detail:
        body["detail"] = detail
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type=PROBLEM_MEDIA_TYPE, headers=headers)


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return problem(
        request,
        status=exc.status,
        type_=exc.type,
        title=exc.title,
        detail=exc.detail,
        errors=exc.errors,
        headers=exc.headers,
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    type_, title = _STATUS_TYPES.get(exc.status_code, ("internal-error", "Something went wrong"))
    return problem(request, status=exc.status_code, type_=type_, title=title)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = [
        {
            "field": ".".join(str(part) for part in err["loc"][1:]) or str(err["loc"][0]),
            "code": str(err["type"]),
            "message": str(err["msg"]),
        }
        for err in exc.errors()
    ]
    return problem(
        request,
        status=422,
        type_="validation-error",
        title="Validation failed",
        detail=f"{len(errors)} field(s) are invalid.",
        errors=errors,
    )


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    structlog.get_logger("errors").exception("unhandled_error", exc_type=type(exc).__name__)
    return problem(request, status=500, type_="internal-error", title="Something went wrong")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled_error)
