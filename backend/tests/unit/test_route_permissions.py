"""CI check: every route declares a permission (API §3.2, ARCHITECTURE §7.2).

Runs against the real application, so any route added later is checked too.
"""

from fastapi import APIRouter, FastAPI

from app.core.auth import CurrentUser, Principal
from app.core.config import Settings
from app.core.permissions import AUTH_USER_READ, PERMISSIONS
from app.core.routing import AUTHENTICATED, PERMISSION_KEY, PUBLIC, declare
from app.main import create_app

# No connections are opened: the app is only built, never started.
SETTINGS = Settings.model_validate(
    {
        "app_env": "test",
        "app_base_url": "http://localhost:5173",
        "database_url": "postgresql+psycopg://user:pass@localhost:5432/db",
        "database_platform_url": "postgresql+psycopg://platform:pass@localhost:5432/db",
        "redis_url": "redis://localhost:6379/0",
        "jwt_secret": "unit-test-secret-that-is-at-least-32-bytes",
    }
)


HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def route_problems(app: FastAPI) -> list[str]:
    """Describe every operation whose permission declaration is missing or inconsistent.

    Reads the OpenAPI document, which lists every route with its `x-permission`
    declaration and, through the bearer security scheme, whether it runs
    `current_user`. A route hidden with `include_in_schema=False` would escape this
    check, so the API defines none.
    """
    problems = []
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            if method not in HTTP_METHODS:
                continue
            name = f"{method.upper()} {path}"
            access = operation.get(PERMISSION_KEY)
            authenticates = any("HTTPBearer" in s for s in operation.get("security", []))
            if access is None:
                problems.append(f"{name}: no permission declaration")
            elif access not in (PUBLIC, AUTHENTICATED) and access not in PERMISSIONS:
                problems.append(f"{name}: unknown permission {access!r}")
            elif access == PUBLIC and authenticates:
                problems.append(f"{name}: declared public but requires a signed-in user")
            elif access != PUBLIC and not authenticates:
                problems.append(f"{name}: declares {access!r} but does not authenticate")
    return problems


def test_every_route_declares_a_permission() -> None:
    app = create_app(SETTINGS)
    assert app.openapi()["paths"], "no routes found"
    assert route_problems(app) == []


def test_checker_reports_each_kind_of_problem() -> None:
    router = APIRouter()

    @router.get("/undeclared")
    async def undeclared() -> None: ...

    @router.get("/unknown", openapi_extra={PERMISSION_KEY: "made.up.permission"})
    async def unknown(user: CurrentUser) -> None: ...

    @router.get("/public-with-user", openapi_extra=declare(PUBLIC))
    async def public_with_user(user: CurrentUser) -> None: ...

    @router.get("/protected-without-user", openapi_extra=declare(AUTH_USER_READ))
    async def protected_without_user() -> None: ...

    @router.get("/fine", openapi_extra=declare(AUTHENTICATED))
    async def fine(user: CurrentUser) -> Principal:
        return user

    app = FastAPI()
    app.include_router(router)
    problems = route_problems(app)
    assert len(problems) == 4
    for path in ("/undeclared", "/unknown", "/public-with-user", "/protected-without-user"):
        assert any(path in problem for problem in problems), path


def test_declare_rejects_unknown_access() -> None:
    try:
        declare("everyone")
    except ValueError:
        return
    raise AssertionError("declare accepted an unknown access value")
