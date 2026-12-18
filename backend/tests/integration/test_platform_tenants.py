"""Super Admin tenant management, against real Postgres, Redis and Mailpit
(API §3.2, §14; PRD FR-AUTH-11, FR-ADM-02, journey J1; DB-15)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.errors import Conflict
from app.modules.auth import service as auth_service
from app.modules.organisation import service as organisation_service
from app.modules.organisation.service import OrganisationDeps
from tests.integration.test_auth_sessions import (
    Accounts,
    accounts,
    api,
    fresh_ip_limit,
    login,
    refresh_with,
)
from tests.integration.test_invites import accept, invite_token, new_address
from tests.integration.test_password_recovery import (
    NEW_PASSWORD,
    bearer,
    can_act,
    field_errors,
    fresh_recovery_limits,
    signed_in,
)
from tests.integration.test_super_admin_sign_in import create_super_admin, sign_in

__all__ = ["accounts", "api", "fresh_ip_limit", "fresh_recovery_limits"]

pytestmark = pytest.mark.usefixtures("clean_database")

TENANTS = "/api/v1/platform/tenants"


@pytest.fixture
def platform_token(api: TestClient, platform_engine: Engine, owner_engine: Engine) -> str:
    """A signed-in Super Admin who has already replaced the bootstrap password."""
    create_super_admin(platform_engine, owner_engine, change_required=False)
    access_token, _ = sign_in(api)
    return access_token


def create(
    api: TestClient, token: str, slug: str, admin_email: str, name: str = "Harbour Foods"
) -> Response:
    response: Response = api.post(
        TENANTS,
        json={"name": name, "slug": slug, "admin_email": admin_email},
        headers=bearer(token),
    )
    return response


def set_status(api: TestClient, token: str, tenant_id: object, status: str) -> Response:
    response: Response = api.patch(
        f"{TENANTS}/{tenant_id}", json={"status": status}, headers=bearer(token)
    )
    return response


def organisation_count(platform_engine: Engine) -> int:
    with platform_engine.begin() as connection:
        count: int = connection.execute(text("SELECT count(*) FROM organisations")).scalar_one()
        return count


def settings_count(app_engine: Engine, org_id: object) -> int:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        count: int = connection.execute(
            text("SELECT count(*) FROM organisation_settings")
        ).scalar_one()
        return count


def tenant_side_invite(
    app_engine: Engine, org_id: object
) -> list[tuple[object, list[str], object, object]]:
    """The invite audit entries and the token's inviter, read in the tenant's context."""
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        rows = connection.execute(
            text("""
                SELECT a.actor_user_id, a.actor_roles, a.changes, r.granted_by
                FROM audit_logs a JOIN user_roles r ON r.user_id::text = a.entity_id
                WHERE a.action = 'auth.user.invite'
            """)
        ).all()
        return [tuple(row) for row in rows]


# --- Create -------------------------------------------------------------------------


def test_creating_a_tenant_invites_its_first_org_admin(
    api: TestClient,
    settings: Settings,
    platform_engine: Engine,
    app_engine: Engine,
    platform_token: str,
) -> None:
    admin_email = new_address()

    response = create(api, platform_token, "harbour-foods", admin_email)

    assert response.status_code == 201
    body = response.json()
    tenant_id = body.pop("id")
    assert body.pop("created_at")
    assert body.pop("updated_at")
    assert body == {
        "name": "Harbour Foods",
        "slug": "harbour-foods",
        "status": "active",
        "active_users": 0,
        "invited_users": 1,
    }
    assert settings_count(app_engine, tenant_id) == 1  # tenant defaults (DATABASE §11.2)
    # The Super Admin is not a member: the invite records the role, not a user.
    assert tenant_side_invite(app_engine, tenant_id) == [
        (None, ["super_admin"], {"roles": ["org_admin"]}, None)
    ]
    with platform_engine.begin() as connection:
        changes = connection.execute(
            text("SELECT changes FROM audit_logs WHERE action = 'platform.tenant.create'")
        ).scalar_one()
    assert changes == {"name": "Harbour Foods", "slug": "harbour-foods"}

    # Journey J1: the Org Admin accepts the invite and signs in to the new tenant.
    assert accept(api, invite_token(settings, admin_email)).status_code == 204
    signed = login(api, admin_email, NEW_PASSWORD)
    assert signed.status_code == 200
    me = api.get("/api/v1/me", headers=bearer(signed.json()["access_token"])).json()
    assert (me["organisation"]["id"], me["roles"]) == (tenant_id, ["org_admin"])


def test_a_taken_slug_or_admin_email_creates_nothing(
    api: TestClient, accounts: Accounts, platform_engine: Engine, platform_token: str
) -> None:
    assert create(api, platform_token, "harbour-foods", new_address()).status_code == 201
    before = organisation_count(platform_engine)

    taken_slug = create(api, platform_token, "harbour-foods", new_address())
    existing_user = accounts.create()
    taken_email = create(api, platform_token, "other-foods", existing_user.email.upper())

    assert (taken_slug.status_code, taken_email.status_code) == (409, 409)
    assert organisation_count(platform_engine) == before + 1  # only the account's own org


def test_a_failed_invite_removes_the_new_organisation(
    api: TestClient,
    platform_engine: Engine,
    app_engine: Engine,
    platform_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[uuid.UUID] = []
    create_defaults = organisation_service.create_defaults

    async def recording(deps: OrganisationDeps, organisation_id: uuid.UUID) -> bool:
        created.append(organisation_id)
        return await create_defaults(deps, organisation_id)

    # The address was free at the check but taken before the invite (a race).
    async def taken(*_args: object, **_kwargs: object) -> uuid.UUID:
        raise Conflict("taken")

    monkeypatch.setattr(organisation_service, "create_defaults", recording)
    monkeypatch.setattr(auth_service, "invite_first_org_admin", taken)

    assert create(api, platform_token, "harbour-foods", new_address()).status_code == 409
    assert organisation_count(platform_engine) == 0
    assert len(created) == 1
    assert settings_count(app_engine, created[0]) == 0


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"name": "H", "slug": "harbour", "admin_email": "a@example.test"}, "name"),
        ({"name": "Harbour", "slug": "Harbour Foods", "admin_email": "a@example.test"}, "slug"),
        ({"name": "Harbour", "slug": "hf", "admin_email": "a@example.test"}, "slug"),
        ({"name": "Harbour", "slug": "harbour", "admin_email": "not-an-email"}, "admin_email"),
        ({"name": "Harbour", "slug": "harbour"}, "admin_email"),
    ],
)
def test_create_validates_the_body(
    api: TestClient, platform_token: str, payload: dict[str, str], field: str
) -> None:
    response = api.post(TENANTS, json=payload, headers=bearer(platform_token))
    assert field in [name for name, _ in field_errors(response)]


# --- List ---------------------------------------------------------------------------


def test_the_tenant_list_shows_metadata_pages_filters_and_sorts(
    api: TestClient, platform_token: str
) -> None:
    for slug, name in (("alpha-co", "Alpha Co"), ("beta-co", "Beta Co"), ("gamma-co", "Gamma Co")):
        tenant = create(api, platform_token, slug, new_address(), name=name).json()
    set_status(api, platform_token, tenant["id"], "suspended")  # gamma

    first = api.get(
        TENANTS, params={"sort": "name", "page_size": 2}, headers=bearer(platform_token)
    )
    assert first.status_code == 200
    body = first.json()
    assert (body["page"], body["page_size"], body["total"]) == (1, 2, 3)
    assert [item["slug"] for item in body["items"]] == ["alpha-co", "beta-co"]
    assert set(body["items"][0]) == {
        "id", "name", "slug", "status", "active_users", "invited_users", "created_at",
        "updated_at",
    }  # fmt: skip
    suspended = api.get(TENANTS, params={"status": "suspended"}, headers=bearer(platform_token))
    assert [item["slug"] for item in suspended.json()["items"]] == ["gamma-co"]
    newest = api.get(TENANTS, headers=bearer(platform_token)).json()["items"]
    assert newest[0]["slug"] == "gamma-co"  # default sort: newest first


@pytest.mark.parametrize(
    "params",
    [{"sort": "slug"}, {"status": "deleted"}, {"page": "0"}, {"page_size": "101"}, {"q": "x"}],
)
def test_the_tenant_list_rejects_bad_or_unknown_parameters(
    api: TestClient, platform_token: str, params: dict[str, str]
) -> None:
    assert api.get(TENANTS, params=params, headers=bearer(platform_token)).status_code == 422


# --- Suspend and reactivate ---------------------------------------------------------


def test_suspending_ends_the_tenants_sessions_at_once(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    platform_engine: Engine,
    platform_token: str,
    super_admin_id: uuid.UUID,
) -> None:
    member = accounts.create()
    member_token, member_refresh = signed_in(api, member)
    assert can_act(api, member_token)  # the state is now cached

    response = set_status(api, platform_token, member.org_id, "suspended")

    assert (response.status_code, response.json()["status"]) == (200, "suspended")
    assert not can_act(api, member_token)
    assert refresh_with(api, settings, member_refresh).status_code == 401
    assert login(api, member.email).status_code == 401
    again = set_status(api, platform_token, member.org_id, "suspended")
    assert (again.status_code, again.json()["updated_at"]) == (
        200,
        response.json()["updated_at"],
    )

    assert set_status(api, platform_token, member.org_id, "active").status_code == 200
    assert login(api, member.email).status_code == 200
    with platform_engine.begin() as connection:
        events = connection.execute(
            text(
                "SELECT action, changes, actor_user_id FROM audit_logs "
                "WHERE entity_id = :e ORDER BY id"
            ),
            {"e": str(member.org_id)},
        ).all()
    suspend = {"status": {"old": "active", "new": "suspended"}}
    reactivate = {"status": {"old": "suspended", "new": "active"}}
    assert [tuple(row) for row in events] == [
        ("platform.tenant.suspend", suspend, super_admin_id),
        ("platform.tenant.reactivate", reactivate, super_admin_id),
    ]


def test_updating_an_unknown_tenant_is_404_and_the_body_is_validated(
    api: TestClient, accounts: Accounts, platform_token: str
) -> None:
    assert set_status(api, platform_token, uuid.uuid4(), "suspended").status_code == 404
    org_id = accounts.create().org_id
    assert field_errors(set_status(api, platform_token, org_id, "deleted")) == [("status", "enum")]


# --- Access -------------------------------------------------------------------------


def test_only_a_super_admin_reaches_the_tenant_routes(
    api: TestClient, accounts: Accounts, platform_engine: Engine, owner_engine: Engine
) -> None:
    tenant_admin = accounts.create()  # an Org Admin
    tenant_token, _ = signed_in(api, tenant_admin)
    requests: list[tuple[str, str, dict[str, str] | None]] = [
        ("GET", TENANTS, None),
        ("POST", TENANTS, {"name": "Harbour", "slug": "harbour", "admin_email": new_address()}),
        ("PATCH", f"{TENANTS}/{tenant_admin.org_id}", {"status": "suspended"}),
    ]
    create_super_admin(platform_engine, owner_engine)  # still on the bootstrap password
    bootstrap_token, _ = sign_in(api)
    for method, url, payload in requests:
        assert api.request(method, url, json=payload).status_code == 401
        tenant_call = api.request(method, url, json=payload, headers=bearer(tenant_token))
        assert tenant_call.status_code == 404
        response = api.request(method, url, json=payload, headers=bearer(bootstrap_token))
        assert (response.status_code, response.json()["type"].rsplit("/", 1)[-1]) == (
            403,
            "password-change-required",
        )
    assert organisation_count(platform_engine) == 1


@pytest.fixture
def super_admin_id(platform_token: str, platform_engine: Engine) -> uuid.UUID:
    with platform_engine.begin() as connection:
        user_id: uuid.UUID = connection.execute(
            text("SELECT entity_id::uuid FROM audit_logs WHERE action = 'auth.login'")
        ).scalar_one()
    return user_id
