"""Super Admin bootstrap, sign-in, forced password change and the tenant-route
boundary, against real Postgres and Redis (API §3.2, §5.1, §12; DATABASE §8.3,
§11.2; FR-AUTH-01, FR-AUTH-02, FR-AUTH-03, FR-AUTH-10, FR-AUTH-11; DB-14)."""

import uuid

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.db import PlatformDatabase
from app.core.permissions import Role, effective_permissions
from app.core.security import hash_password
from app.modules.auth.api import REFRESH_COOKIE
from app.seed.bootstrap import BootstrapRefused, bootstrap_super_admin
from tests.integration.test_auth_sessions import (
    LOGOUT,
    PASSWORD,
    Accounts,
    accounts,
    api,
    csrf,
    fresh_ip_limit,
    login,
    refresh_with,
    use_cookie,
)
from tests.integration.test_password_recovery import bearer, change, field_errors

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

EMAIL = "platform.operator@example.test"
NEW_PASSWORD = "copper-meadow-signal"
TOO_SHORT = "short"
ME = "/api/v1/me"


def create_super_admin(
    platform_engine: Engine, owner_engine: Engine, *, change_required: bool = True
) -> uuid.UUID:
    """The bootstrap Super Admin, created the way `make bootstrap` creates it."""
    with platform_engine.begin() as connection:
        user_id: uuid.UUID = connection.execute(
            text("SELECT auth_bootstrap_platform_admin(:e, :h)"),
            {"e": EMAIL, "h": hash_password(PASSWORD)},
        ).scalar_one()
    if not change_required:
        with owner_engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET password_change_required = false WHERE id = :u"),
                {"u": user_id},
            )
    return user_id


@pytest.fixture
def super_admin(platform_engine: Engine, owner_engine: Engine) -> uuid.UUID:
    return create_super_admin(platform_engine, owner_engine)


def platform_audit(platform_engine: Engine, user_id: uuid.UUID) -> list[tuple[str, str]]:
    with platform_engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT action, outcome FROM audit_logs "
                "WHERE entity_id = :e AND organisation_id IS NULL ORDER BY id"
            ),
            {"e": str(user_id)},
        )
        return [(row.action, row.outcome) for row in rows]


def sign_in(api: TestClient, password: str = PASSWORD) -> tuple[str, str]:
    response = login(api, EMAIL, password)
    assert response.status_code == 200
    refresh_token = response.cookies.get(REFRESH_COOKIE)
    assert refresh_token
    return response.json()["access_token"], refresh_token


def me(api: TestClient, access_token: str) -> Response:
    response: Response = api.get(ME, headers=bearer(access_token))
    return response


# --- Bootstrap ----------------------------------------------------------------------


@pytest.mark.anyio
async def test_bootstrap_creates_one_super_admin_once(
    platform_db: PlatformDatabase, platform_engine: Engine, app_engine: Engine
) -> None:
    user_id = await bootstrap_super_admin(platform_db, email=EMAIL, password=PASSWORD)

    assert user_id is not None
    again = await bootstrap_super_admin(
        platform_db, email="second.operator@example.test", password=PASSWORD
    )
    assert again is None  # the platform role cannot mint a second Super Admin
    with platform_engine.begin() as connection:
        events = connection.execute(
            text("SELECT action, actor_roles, source FROM audit_logs ORDER BY id")
        ).all()
    assert [tuple(row) for row in events] == [("auth.super_admin.bootstrap", [], "system")]
    with app_engine.begin() as connection:
        # Platform events are not visible to tenants, even with no context set.
        assert connection.execute(text("SELECT count(*) FROM audit_logs")).scalar_one() == 0


@pytest.mark.anyio
async def test_bootstrap_refuses_a_weak_password_and_a_taken_email(
    platform_db: PlatformDatabase, accounts: Accounts
) -> None:
    with pytest.raises(BootstrapRefused, match="too_short"):
        await bootstrap_super_admin(platform_db, email=EMAIL, password=TOO_SHORT)
    tenant_user = accounts.create()
    assert (
        await bootstrap_super_admin(platform_db, email=tenant_user.email, password=PASSWORD) is None
    )


def test_only_the_platform_role_can_bootstrap(app_engine: Engine) -> None:
    with app_engine.connect() as connection, pytest.raises(Exception, match="permission denied"):
        connection.execute(
            text("SELECT auth_bootstrap_platform_admin(:e, :h)"), {"e": EMAIL, "h": "x"}
        )


# --- Sign-in ------------------------------------------------------------------------


def test_super_admin_signs_in_without_an_organisation(
    api: TestClient, settings: Settings, platform_engine: Engine, super_admin: uuid.UUID
) -> None:
    access_token, _ = sign_in(api)

    claims = jwt.decode(access_token, settings.jwt_secret.get_secret_value(), algorithms=["HS256"])
    assert claims["sub"] == str(super_admin)
    assert "org" not in claims
    body = me(api, access_token).json()
    assert body == {
        "id": str(super_admin),
        "email": EMAIL,
        "status": "active",
        "organisation": None,
        "roles": ["super_admin"],
        "permissions": {
            key: sorted(scope.value for scope in scopes)
            for key, scopes in effective_permissions([Role.SUPER_ADMIN]).items()
        },
        "employee_id": None,
        "privacy_notice": None,
        "password_change_required": True,
    }
    assert platform_audit(platform_engine, super_admin) == [("auth.login", "success")]


def test_failed_super_admin_logins_are_audited_as_platform_events(
    api: TestClient, platform_engine: Engine, super_admin: uuid.UUID
) -> None:
    assert login(api, EMAIL, "not-the-password").status_code == 401
    assert platform_audit(platform_engine, super_admin) == [("auth.login", "failed")]


def test_a_deactivated_super_admin_loses_access_at_once(
    api: TestClient, settings: Settings, owner_engine: Engine, super_admin: uuid.UUID
) -> None:
    access_token, refresh_token = sign_in(api)
    with owner_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET status = 'deactivated' WHERE id = :u"), {"u": super_admin}
        )
    assert me(api, access_token).status_code == 401
    assert refresh_with(api, settings, refresh_token).status_code == 401
    assert login(api, EMAIL).status_code == 401


def test_super_admins_get_404_from_tenant_routes(
    api: TestClient, accounts: Accounts, super_admin: uuid.UUID
) -> None:
    access_token, _ = sign_in(api)
    for path in ("/api/v1/users", "/api/v1/privacy-notice", f"/api/v1/jobs/{uuid.uuid4()}"):
        response = api.get(path, headers=bearer(access_token))
        assert response.status_code == 404, path
    tenant = accounts.create()
    tenant_token = login(api, tenant.email).json()["access_token"]
    assert api.get("/api/v1/users", headers=bearer(tenant_token)).status_code == 200


def test_super_admin_sessions_refresh_detect_reuse_and_log_out(
    api: TestClient, settings: Settings, platform_engine: Engine, super_admin: uuid.UUID
) -> None:
    _, first = sign_in(api)

    rotated = refresh_with(api, settings, first)
    assert rotated.status_code == 200
    assert "org" not in jwt.decode(
        rotated.json()["access_token"],
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
    )
    second = rotated.cookies.get(REFRESH_COOKIE)
    assert second
    assert refresh_with(api, settings, first).status_code == 401  # reuse ends the family
    assert refresh_with(api, settings, second).status_code == 401

    _, third = sign_in(api)
    use_cookie(api, third)
    assert api.post(LOGOUT, headers=csrf(settings)).status_code == 204
    assert refresh_with(api, settings, third).status_code == 401
    # Every refresh with a revoked token is recorded as reuse.
    assert platform_audit(platform_engine, super_admin) == [
        ("auth.login", "success"),
        ("auth.refresh.reuse_detected", "denied"),
        ("auth.refresh.reuse_detected", "denied"),
        ("auth.login", "success"),
        ("auth.logout", "success"),
        ("auth.refresh.reuse_detected", "denied"),
    ]


# --- Forced password change ---------------------------------------------------------


def test_the_bootstrap_password_must_be_changed_to_a_new_one(
    api: TestClient, settings: Settings, platform_engine: Engine, super_admin: uuid.UUID
) -> None:
    access_token, refresh_token = sign_in(api)

    assert field_errors(change(api, access_token, "wrong-password-here", NEW_PASSWORD)) == [
        ("current_password", "incorrect")
    ]
    assert field_errors(change(api, access_token, PASSWORD, PASSWORD)) == [
        ("new_password", "same_as_current")
    ]
    assert field_errors(change(api, access_token, PASSWORD, "short")) == [
        ("new_password", "too_short")
    ]
    assert change(api, access_token, PASSWORD, NEW_PASSWORD).status_code == 204

    # Every session ends, this one included; the new password works and the flag is gone.
    assert me(api, access_token).status_code == 401
    assert refresh_with(api, settings, refresh_token).status_code == 401
    assert login(api, EMAIL, PASSWORD).status_code == 401
    new_token, _ = sign_in(api, NEW_PASSWORD)
    assert me(api, new_token).json()["password_change_required"] is False
    assert platform_audit(platform_engine, super_admin) == [
        ("auth.login", "success"),
        ("auth.password.change", "failed"),
        ("auth.password.change", "success"),
        ("auth.refresh.reuse_detected", "denied"),
        ("auth.login", "failed"),
        ("auth.login", "success"),
    ]


def test_a_super_admin_can_change_a_password_that_was_not_forced(
    api: TestClient, platform_engine: Engine, owner_engine: Engine
) -> None:
    create_super_admin(platform_engine, owner_engine, change_required=False)
    access_token, _ = sign_in(api)
    assert me(api, access_token).json()["password_change_required"] is False
    assert change(api, access_token, PASSWORD, NEW_PASSWORD).status_code == 204
    sign_in(api, NEW_PASSWORD)


def test_only_super_admin_rows_can_require_a_password_change(
    accounts: Accounts, owner_engine: Engine
) -> None:
    tenant = accounts.create()
    with owner_engine.begin() as connection, pytest.raises(Exception, match="password_change"):
        connection.execute(
            text("UPDATE users SET password_change_required = true WHERE id = :u"),
            {"u": tenant.user_id},
        )
