"""Login, refresh and logout over HTTP, against real Postgres and Redis (API §5.1)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Connection, Engine, text

from app.core import ratelimit
from app.core.config import Settings
from app.core.security import hash_password
from app.main import create_app
from app.modules.auth.api import REFRESH_COOKIE
from tests.integration.test_current_user import ACKNOWLEDGE

pytestmark = pytest.mark.usefixtures("clean_database")

PASSWORD = "violet-harbour-lantern"
LOGIN, REFRESH, LOGOUT = "/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/logout"


@pytest.fixture(autouse=True)
def fresh_ip_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every test client shares one IP; give each test its own login-per-IP counter.
    rule = ratelimit.Rule(f"test-login-ip-{uuid.uuid4().hex}", 20, 60, fail_closed=True)
    monkeypatch.setattr(ratelimit, "LOGIN_PER_IP", rule)


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    # https, because the refresh cookie is Secure.
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        yield client


def csrf(settings: Settings) -> dict[str, str]:
    return {"X-Requested-With": "HRFlow", "Origin": str(settings.app_base_url).rstrip("/")}


@dataclass(frozen=True)
class Account:
    org_id: uuid.UUID
    user_id: uuid.UUID
    email: str


class Accounts:
    def __init__(self, platform_engine: Engine, app_engine: Engine, owner_engine: Engine) -> None:
        self.platform_engine = platform_engine
        self.app_engine = app_engine
        self.owner_engine = owner_engine

    @contextmanager
    def tenant(self, org_id: uuid.UUID) -> Iterator[Connection]:
        with self.app_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)}
            )
            yield connection

    def create(
        self,
        *,
        status: str = "active",
        password: str | None = PASSWORD,
        acknowledged: bool = True,
    ) -> Account:
        with self.platform_engine.begin() as connection:
            org_id: uuid.UUID = connection.execute(
                text(
                    "INSERT INTO organisations (name, slug) VALUES ('Login Org', :s) RETURNING id"
                ),
                {"s": f"login-{uuid.uuid4().hex[:8]}"},
            ).scalar_one()
        email = f"person-{uuid.uuid4().hex[:10]}@example.test"
        with self.tenant(org_id) as connection:
            user_id: uuid.UUID = connection.execute(
                text("""
                    INSERT INTO users (organisation_id, email, status, password_hash)
                    VALUES (:o, :e, :s, :h) RETURNING id
                """),
                {
                    "o": org_id,
                    "e": email,
                    "s": status,
                    "h": hash_password(password) if password else None,
                },
            ).scalar_one()
            connection.execute(
                text("""
                    INSERT INTO user_roles (organisation_id, user_id, role)
                    VALUES (:o, :u, 'org_admin')
                """),
                {"o": org_id, "u": user_id},
            )
            if acknowledged:
                connection.execute(ACKNOWLEDGE, {"o": org_id, "u": user_id})
        return Account(org_id, user_id, email)

    def set_status(self, account: Account, status: str) -> None:
        with self.tenant(account.org_id) as connection:
            connection.execute(
                text("UPDATE users SET status = :s WHERE id = :u"),
                {"s": status, "u": account.user_id},
            )

    def suspend(self, org_id: uuid.UUID) -> None:
        with self.platform_engine.begin() as connection:
            connection.execute(
                text("UPDATE organisations SET status = 'suspended' WHERE id = :o"), {"o": org_id}
            )

    def audit(self, account: Account) -> list[tuple[str, str]]:
        with self.tenant(account.org_id) as connection:
            rows = connection.execute(
                text("SELECT action, outcome FROM audit_logs WHERE entity_id = :e ORDER BY id"),
                {"e": str(account.user_id)},
            )
            return [(row.action, row.outcome) for row in rows]

    def last_login_set(self, account: Account) -> bool:
        with self.tenant(account.org_id) as connection:
            value = connection.execute(
                text("SELECT last_login_at FROM users WHERE id = :u"), {"u": account.user_id}
            ).scalar_one()
        return value is not None

    def expire_refresh_tokens(self, account: Account) -> None:
        # The owner reaches refresh_tokens through its auth_definer policy.
        with self.owner_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE refresh_tokens SET expires_at = now() - interval '1 minute' "
                    "WHERE user_id = :u"
                ),
                {"u": account.user_id},
            )


@pytest.fixture
def accounts(platform_engine: Engine, app_engine: Engine, owner_engine: Engine) -> Accounts:
    return Accounts(platform_engine, app_engine, owner_engine)


def login(api: TestClient, email: str, password: str = PASSWORD) -> Response:
    response: Response = api.post(LOGIN, json={"email": email, "password": password})
    return response


def use_cookie(api: TestClient, token: str | None) -> None:
    """Send only `token` as the refresh cookie on the next requests."""
    api.cookies.clear()
    if token is not None:
        api.cookies.set(REFRESH_COOKIE, token)


def refresh_with(api: TestClient, settings: Settings, token: str) -> Response:
    use_cookie(api, token)
    response: Response = api.post(REFRESH, headers=csrf(settings))
    return response


def generic(response: Response) -> dict[str, object]:
    body = dict(response.json())
    body.pop("request_id", None)
    return body


# --- Login --------------------------------------------------------------------------


def test_login_returns_access_token_and_sets_refresh_cookie(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    response = login(api, account.email.upper())  # email matching ignores case
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    claims = jwt.decode(
        body["access_token"], settings.jwt_secret.get_secret_value(), algorithms=["HS256"]
    )
    assert (claims["sub"], claims["org"], claims["tv"]) == (
        str(account.user_id),
        str(account.org_id),
        1,
    )
    cookie = response.headers["set-cookie"]
    for part in ("HttpOnly", "Secure", "SameSite=strict", "Path=/api/v1/auth", "Max-Age=604800"):
        assert part.lower() in cookie.lower(), part
    assert response.headers["cache-control"] == "no-store"
    assert accounts.last_login_set(account)
    assert accounts.audit(account) == [("auth.login", "success")]


def test_every_login_failure_gets_the_same_answer(api: TestClient, accounts: Accounts) -> None:
    account = accounts.create()
    invited = accounts.create(status="invited", password=None)
    answers = [
        login(api, account.email, "wrong-password-123"),
        login(api, f"nobody-{uuid.uuid4().hex[:10]}@example.test"),
        login(api, invited.email, "anything-at-all"),
    ]
    assert {r.status_code for r in answers} == {401}
    bodies = [generic(r) for r in answers]
    assert bodies[0] == bodies[1] == bodies[2]
    assert "set-cookie" not in answers[0].headers
    assert accounts.audit(account) == [("auth.login", "failed")]


def test_fifth_failure_locks_the_email_even_for_the_right_password(
    api: TestClient, accounts: Accounts
) -> None:
    account = accounts.create()
    for _ in range(5):
        assert login(api, account.email, "wrong-password-123").status_code == 401
    locked = login(api, account.email)
    assert locked.status_code == 429
    assert int(locked.headers["retry-after"]) > 0
    assert accounts.audit(account)[-2:] == [
        ("auth.login", "failed"),
        ("auth.login.lockout", "failed"),
    ]


def test_login_requests_are_limited_per_ip(
    api: TestClient, accounts: Accounts, monkeypatch: pytest.MonkeyPatch
) -> None:
    rule = ratelimit.Rule(f"test-login-ip-{uuid.uuid4().hex}", 2, 60, fail_closed=True)
    monkeypatch.setattr(ratelimit, "LOGIN_PER_IP", rule)
    account = accounts.create()
    assert [login(api, account.email).status_code for _ in range(3)] == [200, 200, 429]


def test_inactive_user_or_organisation_cannot_log_in(api: TestClient, accounts: Accounts) -> None:
    deactivated = accounts.create()
    accounts.set_status(deactivated, "deactivated")
    suspended = accounts.create()
    accounts.suspend(suspended.org_id)
    assert login(api, deactivated.email).status_code == 401
    assert login(api, suspended.email).status_code == 401


def test_login_validates_the_body(api: TestClient) -> None:
    response = api.post(LOGIN, json={"email": "a@example.test"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "password"


# --- Refresh ------------------------------------------------------------------------


def test_refresh_rotates_the_token(api: TestClient, settings: Settings, accounts: Accounts) -> None:
    account = accounts.create()
    first = login(api, account.email).cookies[REFRESH_COOKIE]
    response = refresh_with(api, settings, first)
    assert response.status_code == 200
    second = response.cookies[REFRESH_COOKIE]
    assert second != first
    assert response.json()["access_token"]
    assert refresh_with(api, settings, second).status_code == 200


def test_reusing_a_rotated_token_ends_the_whole_login(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    first = login(api, account.email).cookies[REFRESH_COOKIE]
    second = refresh_with(api, settings, first).cookies[REFRESH_COOKIE]
    assert refresh_with(api, settings, first).status_code == 401
    # The thief's replay also ended the legitimate session.
    assert refresh_with(api, settings, second).status_code == 401
    assert ("auth.refresh.reuse_detected", "denied") in accounts.audit(account)


def test_reuse_does_not_end_other_logins(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    laptop = login(api, account.email).cookies[REFRESH_COOKIE]
    phone = login(api, account.email).cookies[REFRESH_COOKIE]
    refresh_with(api, settings, laptop)
    refresh_with(api, settings, laptop)  # reuse
    assert refresh_with(api, settings, phone).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Requested-With": "HRFlow"},
        {"X-Requested-With": "HRFlow", "Origin": "https://evil.example"},
        {"Origin": "http://localhost:5173"},
    ],
)
def test_refresh_and_logout_require_the_csrf_header_and_same_origin(
    api: TestClient, accounts: Accounts, headers: dict[str, str]
) -> None:
    token = login(api, accounts.create().email).cookies[REFRESH_COOKIE]
    for path in (REFRESH, LOGOUT):
        use_cookie(api, token)
        response = api.post(path, headers=headers)
        assert response.status_code == 403, path


def test_refresh_without_a_valid_cookie_is_rejected(api: TestClient, settings: Settings) -> None:
    use_cookie(api, None)
    assert api.post(REFRESH, headers=csrf(settings)).status_code == 401
    assert refresh_with(api, settings, "not-a-real-token").status_code == 401


def test_expired_refresh_token_is_rejected(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    token = login(api, account.email).cookies[REFRESH_COOKIE]
    accounts.expire_refresh_tokens(account)
    assert refresh_with(api, settings, token).status_code == 401


def test_refresh_stops_working_once_the_user_is_deactivated(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    token = login(api, account.email).cookies[REFRESH_COOKIE]
    accounts.set_status(account, "deactivated")
    assert refresh_with(api, settings, token).status_code == 401


# --- Logout -------------------------------------------------------------------------


def test_logout_revokes_the_login_and_clears_the_cookie(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    token = login(api, account.email).cookies[REFRESH_COOKIE]
    use_cookie(api, token)
    response = api.post(LOGOUT, headers=csrf(settings))
    assert response.status_code == 204
    assert 'hrflow_refresh=""' in response.headers["set-cookie"]
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert refresh_with(api, settings, token).status_code == 401
    assert ("auth.logout", "success") in accounts.audit(account)


def test_logout_without_a_session_still_succeeds(api: TestClient, settings: Settings) -> None:
    use_cookie(api, None)
    assert api.post(LOGOUT, headers=csrf(settings)).status_code == 204
    use_cookie(api, "not-a-real-token")
    response = api.post(LOGOUT, headers=csrf(settings))
    assert response.status_code == 204
