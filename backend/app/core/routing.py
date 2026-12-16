"""API path constants (API §2.1) and route permission declarations (API §3.2).

Routers declare their full prefix so logged route templates are complete (for
example `/api/v1/health/live`).

Every route declares who may call it with `openapi_extra=declare(...)`: a
registered permission, `AUTHENTICATED` (any signed-in user, checks in the
service) or `PUBLIC`. A test fails if a route has no declaration
(`tests/unit/test_route_permissions.py`). The declaration also appears in the
OpenAPI document as `x-permission`.
"""

from typing import Any, Final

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
