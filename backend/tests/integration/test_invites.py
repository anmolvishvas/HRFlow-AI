"""User invites over HTTP, against real Postgres, Redis and Mailpit (API §5.1;
FR-AUTH-04, FR-AUTH-06, FR-AUTH-07)."""

import asyncio
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.db import create_database
from app.core.security import hash_password
from app.core.tenancy import TenantContext
from app.modules.auth import repository
from tests.integration.test_auth_sessions import (
    PASSWORD,
    Account,
    Accounts,
    accounts,
    api,
    fresh_ip_limit,
    login,
)
from tests.integration.test_current_user import ACKNOWLEDGE
from tests.integration.test_password_recovery import (
    NEW_PASSWORD,
    bearer,
    deliver,
    field_errors,
    fresh_recovery_limits,
    messages,
    outbox_count,
    signed_in,
)

__all__ = ["accounts", "api", "fresh_ip_limit", "fresh_recovery_limits"]

pytestmark = pytest.mark.usefixtures("clean_database")

INVITE, ACCEPT = "/api/v1/users/invite", "/api/v1/auth/invites/accept"


def details_path(token: str) -> str:
    return f"/api/v1/auth/invites/{token}"


def resend_path(user_id: object) -> str:
    return f"/api/v1/users/{user_id}/resend-invite"


def new_address() -> str:
    return f"invitee-{uuid.uuid4().hex[:10]}@example.test"


def add_member(accounts: Accounts, org_id: uuid.UUID, role: str) -> Account:
    """An active user with `role` in an existing organisation."""
    address = f"member-{uuid.uuid4().hex[:10]}@example.test"
    with accounts.tenant(org_id) as connection:
        user_id: uuid.UUID = connection.execute(
            text("""
                INSERT INTO users (organisation_id, email, status, password_hash)
                VALUES (:o, :e, 'active', :h) RETURNING id
            """),
            {"o": org_id, "e": address, "h": hash_password(PASSWORD)},
        ).scalar_one()
        connection.execute(
            text("INSERT INTO user_roles (organisation_id, user_id, role) VALUES (:o, :u, :r)"),
            {"o": org_id, "u": user_id, "r": role},
        )
        connection.execute(ACKNOWLEDGE, {"o": org_id, "u": user_id})
    return Account(org_id, user_id, address)


def invite(
    api: TestClient, access_token: str, address: str, roles: list[str] | None = None
) -> Response:
    response: Response = api.post(
        INVITE,
        json={"email": address, "roles": roles or ["employee"]},
        headers=bearer(access_token),
    )
    return response


def invite_token(settings: Settings, address: str) -> str:
    deliver(settings)
    body = messages(address)[-1]["Text"]
    base = re.escape(str(settings.app_base_url).rstrip("/"))
    match = re.search(base + r"/accept-invite#token=([A-Za-z0-9_-]+)\s", body)
    assert match, "no invite link in the email"
    return match.group(1)


def accept(api: TestClient, token: str, password: str = NEW_PASSWORD) -> Response:
    response: Response = api.post(ACCEPT, json={"token": token, "password": password})
    return response


def user_row(accounts: Accounts, org_id: uuid.UUID, user_id: object) -> dict[str, object]:
    with accounts.tenant(org_id) as connection:
        row = connection.execute(
            text("""
                SELECT u.status, u.password_hash IS NOT NULL AS has_password,
                       array_agg(r.role ORDER BY r.role) AS roles,
                       array_agg(r.granted_by) AS granted_by
                FROM users u JOIN user_roles r ON r.user_id = u.id
                WHERE u.id = :u GROUP BY u.status, u.password_hash
            """),
            {"u": user_id},
        ).mappings()
        return dict(row.one())


def audit_entries(
    accounts: Accounts, org_id: uuid.UUID, user_id: object
) -> list[tuple[str, object]]:
    with accounts.tenant(org_id) as connection:
        rows = connection.execute(
            text("SELECT action, changes FROM audit_logs WHERE entity_id = :e ORDER BY id"),
            {"e": str(user_id)},
        )
        return [(row.action, row.changes) for row in rows]


@pytest.fixture
def admin(api: TestClient, accounts: Accounts) -> tuple[Account, str]:
    """An Org Admin and their access token."""
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    return account, access_token


# --- Invite -------------------------------------------------------------------------


def test_an_org_admin_invites_a_user_who_gets_a_link(
    api: TestClient, settings: Settings, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    address = new_address()
    response = invite(api, access_token, address, ["manager", "employee"])

    assert response.status_code == 201
    body = response.json()
    assert (body["email"], body["status"], sorted(body["roles"])) == (
        address,
        "invited",
        ["employee", "manager"],
    )
    row = user_row(accounts, account.org_id, body["id"])
    assert (row["status"], row["has_password"], row["roles"]) == (
        "invited",
        False,
        ["employee", "manager"],
    )
    assert row["granted_by"] == [account.user_id, account.user_id]
    assert audit_entries(accounts, account.org_id, body["id"]) == [
        ("auth.user.invite", {"roles": ["employee", "manager"]})
    ]

    token = invite_token(settings, address)
    [message] = messages(address)
    assert message["Subject"] == "You're invited to Login Org on HRFlow AI"
    assert "expires in 72 hours" in message["Text"]
    assert len(token) >= 43


def test_the_invitee_sees_who_invited_them_then_sets_a_password(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    owner_engine: Engine,
    admin: tuple[Account, str],
) -> None:
    account, access_token = admin
    address = new_address()
    user_id = invite(api, access_token, address).json()["id"]
    token = invite_token(settings, address)

    details = api.get(details_path(token))
    assert details.status_code == 200
    assert details.json() == {"email": address, "organisation_name": "Login Org"}
    assert details.headers["cache-control"] == "no-store"

    assert accept(api, token).status_code == 204
    assert user_row(accounts, account.org_id, user_id)["status"] == "active"
    assert login(api, address, NEW_PASSWORD).status_code == 200
    assert [a for a, _ in audit_entries(accounts, account.org_id, user_id)] == [
        "auth.user.invite",
        "auth.invite.accept",
        "auth.login",
    ]

    # The link works once, and is marked used in the same transaction.
    with owner_engine.begin() as connection:
        used = connection.execute(
            text("SELECT used_at IS NOT NULL FROM user_tokens WHERE user_id = :u"),
            {"u": user_id},
        ).scalar_one()
    assert used
    assert api.get(details_path(token)).status_code == 404
    assert field_errors(accept(api, token, "another-fresh-password")) == [
        ("token", "invalid_or_expired")
    ]


def test_only_an_invited_user_can_be_activated(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    # The guard a concurrent second accept relies on: an active user's password stays.
    account = accounts.create()

    async def activate() -> bool:
        db = create_database(settings)
        try:
            async with db.transaction(TenantContext(account.org_id)) as session:
                return await repository.activate_invited_user(session, account.user_id, "x")
        finally:
            await db.dispose()

    assert asyncio.run(activate()) is False
    assert login(api, account.email, PASSWORD).status_code == 200


def test_accepting_applies_the_password_policy_and_keeps_the_link(
    api: TestClient, settings: Settings, admin: tuple[Account, str]
) -> None:
    _, access_token = admin
    address = new_address()
    invite(api, access_token, address)
    token = invite_token(settings, address)
    assert field_errors(accept(api, token, "short")) == [("password", "too_short")]
    assert accept(api, token).status_code == 204


def test_an_expired_or_unknown_invite_link_does_not_work(
    api: TestClient, settings: Settings, owner_engine: Engine, admin: tuple[Account, str]
) -> None:
    _, access_token = admin
    address = new_address()
    user_id = invite(api, access_token, address).json()["id"]
    token = invite_token(settings, address)
    with owner_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE user_tokens SET expires_at = now() - interval '1 second' WHERE user_id = :u"
            ),
            {"u": user_id},
        )
    assert api.get(details_path(token)).status_code == 404
    assert field_errors(accept(api, token)) == [("token", "invalid_or_expired")]
    assert api.get(details_path("not-a-real-token")).status_code == 404


def test_an_invite_stops_working_when_the_organisation_is_suspended(
    api: TestClient, settings: Settings, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    address = new_address()
    invite(api, access_token, address)
    token = invite_token(settings, address)
    accounts.suspend(account.org_id)
    assert api.get(details_path(token)).status_code == 404
    assert field_errors(accept(api, token)) == [("token", "invalid_or_expired")]


def test_an_email_already_in_use_cannot_be_invited(
    api: TestClient, app_engine: Engine, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    elsewhere = accounts.create()  # emails are unique across organisations (DB-01)
    for address in (account.email, elsewhere.email, elsewhere.email.upper()):
        response = invite(api, access_token, address)
        assert response.status_code == 409
        assert response.json()["detail"] == "This email address cannot be invited."
    assert outbox_count(app_engine, account.org_id) == 0


@pytest.mark.parametrize(
    "body",
    [
        {"email": "someone@example.test", "roles": []},
        {"email": "someone@example.test", "roles": ["super_admin"]},
        {"email": "someone@example.test", "roles": ["employee", "employee"]},
        {"email": "someone@example.test", "roles": ["owner"]},
        {"email": "not-an-email", "roles": ["employee"]},
        {"roles": ["employee"]},
    ],
)
def test_invite_validates_the_body(
    api: TestClient, admin: tuple[Account, str], body: dict[str, object]
) -> None:
    _, access_token = admin
    response = api.post(INVITE, json=body, headers=bearer(access_token))
    assert response.status_code == 422


def test_only_an_org_admin_can_invite(api: TestClient, accounts: Accounts) -> None:
    admin_account = accounts.create()
    assert api.post(INVITE, json={"email": new_address(), "roles": ["employee"]}).status_code == 401
    for role in ("hr_manager", "manager", "employee"):
        member = add_member(accounts, admin_account.org_id, role)
        access_token, _ = signed_in(api, member)
        assert invite(api, access_token, new_address()).status_code == 403


# --- Resend -------------------------------------------------------------------------


def test_a_resent_invite_replaces_the_earlier_link(
    api: TestClient, settings: Settings, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    address = new_address()
    user_id = invite(api, admin_token, address).json()["id"]
    first = invite_token(settings, address)
    hr = add_member(accounts, account.org_id, "hr_manager")
    hr_token, _ = signed_in(api, hr)

    response = api.post(resend_path(user_id), headers=bearer(hr_token))
    assert (response.status_code, response.content) == (202, b"")
    second = invite_token(settings, address)

    assert second != first
    assert api.get(details_path(first)).status_code == 404
    assert accept(api, second).status_code == 204
    assert "auth.invite.resend" in [a for a, _ in audit_entries(accounts, account.org_id, user_id)]


def test_resend_needs_an_open_invite_in_the_callers_organisation(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    other_org = accounts.create()
    other_invite = add_member(accounts, other_org.org_id, "employee")
    accounts.set_status(other_invite, "invited")

    active = api.post(resend_path(account.user_id), headers=bearer(access_token))
    assert active.status_code == 409
    assert active.json()["detail"] == "This user has already accepted their invite."
    # Another organisation's user, or no user at all: 404, never 403 (FR-AUTH-07).
    for user_id in (other_invite.user_id, uuid.uuid4()):
        assert api.post(resend_path(user_id), headers=bearer(access_token)).status_code == 404


def test_only_org_admins_and_hr_can_resend(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    user_id = invite(api, admin_token, new_address()).json()["id"]
    assert api.post(resend_path(user_id)).status_code == 401
    for role in ("recruiter", "manager", "employee"):
        member = add_member(accounts, account.org_id, role)
        member_token, _ = signed_in(api, member)
        assert api.post(resend_path(user_id), headers=bearer(member_token)).status_code == 403


# --- Limits -------------------------------------------------------------------------


def test_invite_links_are_limited_per_ip(api: TestClient) -> None:
    statuses = [api.get(details_path(f"guess-{n}")).status_code for n in range(3)]
    statuses += [accept(api, f"guess-{n}").status_code for n in range(3)]
    assert statuses == [404] * 3 + [422] * 2 + [429]
