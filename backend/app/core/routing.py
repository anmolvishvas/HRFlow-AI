"""API path constants (API §2.1) and route permission declarations (API §3.2).

Routers declare their full prefix so logged route templates are complete (for
example `/api/v1/health/live`).

Every route declares who may call it with `openapi_extra=declare(...)`: a
registered permission, `AUTHENTICATED` (any signed-in user, checks in the
service) or `PUBLIC`. A test fails if a route has no declaration
(`tests/unit/test_route_permissions.py`). The declaration also appears in the
OpenAPI document as `x-permission`.
"""

from collections.abc import Callable
from typing import Any, Final

from fastapi import Request
from pydantic import BaseModel

from app.core.errors import FieldError, ValidationError
from app.core.permissions import Permission

API_PREFIX = "/api/v1"

PERMISSION_KEY: Final = "x-permission"
PUBLIC: Final = "public"
AUTHENTICATED: Final = "authenticated"


def declare(access: Permission | str) -> dict[str, Any]:
    """`openapi_extra` for a route: a Permission, `AUTHENTICATED` or `PUBLIC`."""
    if isinstance(access, Permission):
        return {PERMISSION_KEY: access.key}
    if access not in (PUBLIC, AUTHENTICATED):
        raise ValueError(f"unknown route access {access!r}")
    return {PERMISSION_KEY: access}


# --- Collections (API §2.2, §2.6) -----------------------------------------------------

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100  # NFR-PERF-05


class Page[T](BaseModel):
    """A page of a collection: `{items, page, page_size, total}`."""

    items: list[T]
    page: int
    page_size: int
    total: int


def only_query_params(*allowed: str) -> Callable[[Request], None]:
    """A route dependency: 422 for any query parameter the endpoint does not list (API §2.6)."""

    def check(request: Request) -> None:
        unknown = sorted(set(request.query_params) - set(allowed))
        if unknown:
            raise ValidationError(
                *(
                    FieldError(name, "unknown_parameter", "This parameter is not supported.")
                    for name in unknown
                )
            )

    return check
