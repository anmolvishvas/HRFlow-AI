"""`current_user` against real Postgres and Redis (API §3.2 steps 2, 3 and 5; FR-AUTH-09)."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis import Redis
from sqlalchemy import Engine, text

from app.core import auth as auth_module
from app.core.auth import PRINCIPAL_CACHE_TTL_S, PRIVACY_NOTICE_VERSION, CurrentUser
from app.core.config import Settings
from app.core.ratelimit import Rule
from app.core.routing import AUTHENTICATED, declare
from app.core.security import issue_access_token
from app.main import create_app

pytestmark = pytest.mark.usefixtures("clean_database")

PROBE = "/api/v1/test/whoami"


def build_app(settings: Settings) -> FastAPI:
    """The real app plus one test-only route that needs a signed-in user."""
    router = APIRouter()

    @router.get(PROBE, openapi_extra=declare(AUTHENTICATED))
    async def whoami(user: CurrentUser) -> dict[str, object]:
        return {
            "user_id": str(user.user_id),
            "organisation_id": str(user.organisation_id),
            "roles": sorted(user.roles),
        }

    app = create_app(settings)
    app.include_router(router)
    return app


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    with TestClient(build_app(settings)) as client:
        yield client


@pytest.fixture
def redis(settings: Settings) -> Iterator[Redis]:
    client: Redis = Redis.from_url(str(settings.redis_url))
    yield client
    client.close()


@dataclass(frozen=True)
class Member:
    org_id: uuid.UUID
    user_id: uuid.UUID


# Most tests act as users who already acknowledged the privacy notice (FR-CMP-01).
ACKNOWLEDGE = text(
    "INSERT INTO privacy_acknowledgements (organisation_id, user_id, notice_version) "
    "VALUES (:o, :u, :v)"
).bindparams(v=PRIVACY_NOTICE_VERSION)


class People:
    def __init__(self, platform_engine: Engine, app_engine: Engine) -> None:
        self.platform_engine = platform_engine
        self.app_engine = app_engine

    def organisation(self) -> uuid.UUID:
        with self.platform_engine.begin() as connection:
            org_id: uuid.UUID = connection.execute(
                text("INSERT INTO organisations (name, slug) VALUES (:n, :s) RETURNING id"),
                {"n": "Probe Org", "s": f"probe-{uuid.uuid4().hex[:8]}"},
            ).scalar_one()
        return org_id

    def member(
        self, *roles: str, org_id: uuid.UUID | None = None, acknowledged: bool = True
    ) -> Member:
        org_id = org_id or self.organisation()
        with self.app_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)}
            )
            user_id: uuid.UUID = connection.execute(
                text("""
                    INSERT INTO users (organisation_id, email, status, token_version)
                    VALUES (:o, :e, 'active', 2) RETURNING id
                """),
                {"o": org_id, "e": f"member-{uuid.uuid4().hex[:8]}@example.test"},
            ).scalar_one()
            for role in roles:
                connection.execute(
                    text("""
                        INSERT INTO user_roles (organisation_id, user_id, role)
                        VALUES (:o, :u, :r)
                    """),
                    {"o": org_id, "u": user_id, "r": role},
                )
            if acknowledged:
                connection.execute(ACKNOWLEDGE, {"o": org_id, "u": user_id})
        return Member(org_id, user_id)

    def set_user_status(self, member: Member, status: str) -> None:
        with self.app_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": str(member.org_id)}
            )
            connection.execute(
                text("UPDATE users SET status = :s WHERE id = :u"),
                {"s": status, "u": member.user_id},
            )

    def suspend(self, org_id: uuid.UUID) -> None:
        with self.platform_engine.begin() as connection:
            connection.execute(
                text("UPDATE organisations SET status = 'suspended' WHERE id = :o"), {"o": org_id}
            )


@pytest.fixture
def people(platform_engine: Engine, app_engine: Engine) -> People:
    return People(platform_engine, app_engine)


def bearer(
    settings: Settings,
    user_id: uuid.UUID,
    org_id: uuid.UUID | None,
    *,
    token_version: int = 2,
) -> dict[str, str]:
    token = issue_access_token(
        secret=settings.jwt_secret.get_secret_value(),
        user_id=user_id,
        organisation_id=org_id,
        token_version=token_version,
        ttl=timedelta(minutes=15),
        now=datetime.now(UTC),
    )
    return {"Authorization": f"Bearer {token}"}


def assert_unauthenticated(response_status: int, body: dict[str, object]) -> None:
    assert response_status == 401
    assert str(body["type"]).endswith("/unauthenticated")
    # One generic answer: never says whether the token, user or organisation failed.
    assert "detail" not in body


def test_valid_token_yields_the_user_with_roles_from_the_database(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("hr_manager", "employee")
    response = api.get(PROBE, headers=bearer(settings, member.user_id, member.org_id))
    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(member.user_id),
        "organisation_id": str(member.org_id),
        "roles": ["employee", "hr_manager"],
    }


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Basic dXNlcjpwYXNz"}, {"Authorization": "Bearer not.a.jwt"}],
)
def test_missing_or_invalid_credentials_are_rejected(
    api: TestClient, headers: dict[str, str]
) -> None:
    response = api.get(PROBE, headers=headers)
    assert_unauthenticated(response.status_code, response.json())


def test_token_signed_with_another_secret_is_rejected(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("employee")
    forged = settings.model_copy(
        update={"jwt_secret": SecretStr("another-secret-of-at-least-32-bytes!")}
    )
    response = api.get(PROBE, headers=bearer(forged, member.user_id, member.org_id))
    assert_unauthenticated(response.status_code, response.json())


def test_stale_token_version_is_rejected(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("employee")
    headers = bearer(settings, member.user_id, member.org_id, token_version=1)
    response = api.get(PROBE, headers=headers)
    assert_unauthenticated(response.status_code, response.json())


def test_deactivated_user_is_rejected(api: TestClient, settings: Settings, people: People) -> None:
    member = people.member("employee")
    people.set_user_status(member, "deactivated")
    response = api.get(PROBE, headers=bearer(settings, member.user_id, member.org_id))
    assert_unauthenticated(response.status_code, response.json())


def test_user_of_a_suspended_organisation_is_rejected(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("org_admin")
    people.suspend(member.org_id)
    response = api.get(PROBE, headers=bearer(settings, member.user_id, member.org_id))
    assert_unauthenticated(response.status_code, response.json())


def test_token_naming_another_organisation_is_rejected(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("org_admin")
    other_org = people.member("org_admin").org_id
    response = api.get(PROBE, headers=bearer(settings, member.user_id, other_org))
    assert_unauthenticated(response.status_code, response.json())


def test_unknown_user_is_rejected(api: TestClient, settings: Settings, people: People) -> None:
    org_id = people.organisation()
    response = api.get(PROBE, headers=bearer(settings, uuid.uuid4(), org_id))
    assert_unauthenticated(response.status_code, response.json())


def test_token_without_organisation_for_a_non_super_admin_is_rejected(
    api: TestClient, settings: Settings, people: People
) -> None:
    # A token with no `org` is checked as a Super Admin's (DB-14); a tenant user or an
    # unknown ID is not one, so it fails closed.
    member = people.member("org_admin")
    for user_id in (member.user_id, uuid.uuid4()):
        response = api.get(PROBE, headers=bearer(settings, user_id, None))
        assert_unauthenticated(response.status_code, response.json())


def test_state_is_cached_for_at_most_60_seconds(
    api: TestClient, settings: Settings, people: People, redis: Redis
) -> None:
    member = people.member("employee")
    headers = bearer(settings, member.user_id, member.org_id)
    assert api.get(PROBE, headers=headers).status_code == 200

    key = f"auth:principal:{member.org_id}:{member.user_id}"
    # redis-py 7 types sync replies as possibly awaitable; isinstance narrows them.
    ttl = redis.ttl(key)
    assert isinstance(ttl, int)
    assert 0 < ttl <= PRINCIPAL_CACHE_TTL_S
    cached = redis.get(key)
    assert isinstance(cached, bytes)
    assert b"example.test" not in cached  # IDs, statuses and role names only

    # A deactivation is seen once the cached entry ends (here: removed early).
    people.set_user_status(member, "deactivated")
    assert api.get(PROBE, headers=headers).status_code == 200
    redis.delete(key)
    assert api.get(PROBE, headers=headers).status_code == 401


def test_database_is_used_when_redis_is_unavailable(settings: Settings, people: People) -> None:
    member = people.member("employee")
    broken = settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/0"})
    with TestClient(build_app(broken)) as client:
        ok = client.get(PROBE, headers=bearer(settings, member.user_id, member.org_id))
        people.set_user_status(member, "deactivated")
        rejected = client.get(PROBE, headers=bearer(settings, member.user_id, member.org_id))
    assert ok.status_code == 200
    assert rejected.status_code == 401


def test_too_many_requests_returns_429_with_retry_after(
    api: TestClient, settings: Settings, people: People, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        auth_module, "DEFAULT_PER_USER", Rule("test-user", limit=2, window_s=60, fail_closed=False)
    )
    member = people.member("employee")
    headers = bearer(settings, member.user_id, member.org_id)
    assert [api.get(PROBE, headers=headers).status_code for _ in range(2)] == [200, 200]
    response = api.get(PROBE, headers=headers)
    assert response.status_code == 429
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"].endswith("/rate-limited")
    assert 0 < int(response.headers["Retry-After"]) <= 60
