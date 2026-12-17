"""Listing users, changing roles, deactivating and reactivating, against real
Postgres and Redis (API §5.1; FR-AUTH-06, FR-AUTH-07, FR-AUTH-09, FR-AUTH-10)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from app.core.config import Settings
from tests.integration.test_auth_sessions import (
    Account,
    Accounts,
    accounts,
    api,
    fresh_ip_limit,
    login,
    refresh_with,
)
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, can_act, field_errors, signed_in

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

USERS = "/api/v1/users"


def roles_path(user_id: object) -> str:
    return f"{USERS}/{user_id}/roles"


def command(api: TestClient, access_token: str, user_id: object, name: str) -> Response:
    response: Response = api.post(f"{USERS}/{user_id}/{name}", headers=bearer(access_token))
    return response


def set_roles(
    api: TestClient, access_token: str, user_id: object, roles: list[str], version: int
) -> Response:
    response: Response = api.patch(
        roles_path(user_id), json={"roles": roles, "version": version}, headers=bearer(access_token)
    )
    return response


def audit_changes(accounts: Accounts, account: Account) -> list[tuple[str, object]]:
    with accounts.tenant(account.org_id) as connection:
        rows = connection.execute(
            text(
                "SELECT action, changes FROM audit_logs "
                "WHERE entity_id = :e AND action LIKE 'auth.user.%' ORDER BY id"
            ),
            {"e": str(account.user_id)},
        )
        return [(row.action, row.changes) for row in rows]


@pytest.fixture
def admin(api: TestClient, accounts: Accounts) -> tuple[Account, str]:
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    return account, access_token


# --- List ---------------------------------------------------------------------------


def test_org_admins_and_hr_list_their_own_organisations_users(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    hr = add_member(accounts, account.org_id, "hr_manager")
    employee = add_member(accounts, account.org_id, "employee")
    accounts.create()  # another organisation's admin, never listed
    hr_token, _ = signed_in(api, hr)

    for access_token in (admin_token, hr_token):
        response = api.get(USERS, headers=bearer(access_token))
        assert response.status_code == 200
        body = response.json()
        assert (body["page"], body["page_size"], body["total"]) == (1, 25, 3)
        listed = {item["id"]: item for item in body["items"]}
        assert set(listed) == {str(account.user_id), str(hr.user_id), str(employee.user_id)}
        assert listed[str(employee.user_id)]["roles"] == ["employee"]
        assert listed[str(employee.user_id)]["status"] == "active"
        assert listed[str(employee.user_id)]["version"] == 1


def test_the_user_list_pages_filters_and_sorts(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    members = [add_member(accounts, account.org_id, "employee") for _ in range(3)]
    accounts.set_status(members[0], "deactivated")
    headers = bearer(access_token)

    by_email = api.get(USERS, params={"sort": "email", "page_size": 2}, headers=headers).json()
    second = api.get(USERS, params={"sort": "email", "page_size": 2, "page": 2}, headers=headers)
    emails = [i["email"] for i in by_email["items"]] + [i["email"] for i in second.json()["items"]]
    assert emails == sorted([account.email] + [m.email for m in members])
    assert by_email["total"] == 4

    beyond = api.get(USERS, params={"page": 9}, headers=headers).json()
    assert (beyond["items"], beyond["total"]) == ([], 4)

    deactivated = api.get(USERS, params={"status": "deactivated"}, headers=headers).json()
    assert [i["id"] for i in deactivated["items"]] == [str(members[0].user_id)]
    both = api.get(USERS, params=[("status", "active"), ("status", "deactivated")], headers=headers)
    assert both.json()["total"] == 4


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"page_size": 101}, "page_size"),
        ({"page": 0}, "page"),
        ({"status": "gone"}, "status.0"),
        ({"sort": "last_login_at"}, "sort"),
        ({"department": "x"}, "department"),
    ],
)
def test_the_user_list_rejects_bad_or_unknown_parameters(
    api: TestClient, admin: tuple[Account, str], params: dict[str, object], field: str
) -> None:
    _, access_token = admin
    response = api.get(USERS, params=params, headers=bearer(access_token))
    assert field in [name for name, _ in field_errors(response)]


def test_other_roles_cannot_list_users(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, _ = admin
    assert api.get(USERS).status_code == 401
    for role in ("recruiter", "manager", "employee"):
        member_token, _ = signed_in(api, add_member(accounts, account.org_id, role))
        assert api.get(USERS, headers=bearer(member_token)).status_code == 403


# --- Roles --------------------------------------------------------------------------


def test_changing_roles_takes_effect_at_once_and_is_audited(
    api: TestClient, settings: Settings, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    member_token, member_refresh = signed_in(api, member)
    assert can_act(api, member_token)  # caches the member's state

    response = set_roles(api, admin_token, member.user_id, ["manager", "hr_manager"], 1)

    assert response.status_code == 200
    assert (response.json()["roles"], response.json()["version"]) == (["hr_manager", "manager"], 2)
    assert not can_act(api, member_token)
    refreshed = refresh_with(api, settings, member_refresh)
    assert refreshed.status_code == 200  # the session continues with the new roles
    assert api.get(USERS, headers=bearer(refreshed.json()["access_token"])).status_code == 200
    assert audit_changes(accounts, member) == [
        (
            "auth.user.roles_change",
            {"roles": {"old": ["employee"], "new": ["hr_manager", "manager"]}},
        )
    ]


def test_a_stale_version_is_rejected_and_the_same_roles_change_nothing(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    assert set_roles(api, admin_token, member.user_id, ["manager"], 1).status_code == 200

    stale = set_roles(api, admin_token, member.user_id, ["recruiter"], 1)
    assert stale.status_code == 409
    assert stale.json()["detail"].startswith("This user has changed")

    same = set_roles(api, admin_token, member.user_id, ["manager"], 1)
    assert (same.status_code, same.json()["version"]) == (200, 2)
    assert len(audit_changes(accounts, member)) == 1


def test_an_org_admin_cannot_remove_their_own_org_admin_role(
    api: TestClient, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    removed = set_roles(api, admin_token, account.user_id, ["hr_manager"], 1)
    assert removed.status_code == 409
    assert removed.json()["detail"] == "You cannot remove your own Org Admin role."
    kept = set_roles(api, admin_token, account.user_id, ["org_admin", "hr_manager"], 1)
    assert kept.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"roles": [], "version": 1},
        {"roles": ["super_admin"], "version": 1},
        {"roles": ["manager", "manager"], "version": 1},
        {"roles": ["manager"]},
        {"roles": ["manager"], "version": 0},
    ],
)
def test_role_changes_validate_the_body(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str], body: dict[str, object]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    response = api.patch(roles_path(member.user_id), json=body, headers=bearer(admin_token))
    assert response.status_code == 422


def test_only_org_admins_change_roles_and_only_in_their_organisation(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    other = accounts.create()
    assert (
        api.patch(roles_path(member.user_id), json={"roles": ["manager"], "version": 1}).status_code
        == 401
    )
    hr_token, _ = signed_in(api, add_member(accounts, account.org_id, "hr_manager"))
    assert set_roles(api, hr_token, member.user_id, ["manager"], 1).status_code == 403
    for user_id in (other.user_id, uuid.uuid4()):
        assert set_roles(api, admin_token, user_id, ["manager"], 1).status_code == 404


# --- Deactivate and reactivate ------------------------------------------------------


def test_deactivation_ends_access_at_once_and_is_audited(
    api: TestClient, settings: Settings, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    member_token, member_refresh = signed_in(api, member)
    assert can_act(api, member_token)

    response = command(api, admin_token, member.user_id, "deactivate")

    assert (response.status_code, response.json()["status"]) == (200, "deactivated")
    assert not can_act(api, member_token)
    assert refresh_with(api, settings, member_refresh).status_code == 401
    assert login(api, member.email).status_code == 401
    assert audit_changes(accounts, member) == [
        ("auth.user.deactivate", {"status": {"old": "active", "new": "deactivated"}})
    ]
    again = command(api, admin_token, member.user_id, "deactivate")
    assert (again.status_code, again.json()["version"]) == (200, response.json()["version"])
    assert len(audit_changes(accounts, member)) == 1
    # The old session's refresh token was revoked, so reactivation does not revive it.
    assert command(api, admin_token, member.user_id, "reactivate").status_code == 200
    assert refresh_with(api, settings, member_refresh).status_code == 401


def test_reactivation_restores_sign_in_or_the_invite_state(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    invited = add_member(accounts, account.org_id, "employee")
    with accounts.tenant(account.org_id) as connection:
        connection.execute(
            text("UPDATE users SET password_hash = NULL, status = 'invited' WHERE id = :u"),
            {"u": invited.user_id},
        )
    for target in (member, invited):
        assert command(api, admin_token, target.user_id, "deactivate").status_code == 200

    back = command(api, admin_token, member.user_id, "reactivate")
    assert (back.status_code, back.json()["status"]) == (200, "active")
    assert login(api, member.email).status_code == 200
    assert command(api, admin_token, invited.user_id, "reactivate").json()["status"] == "invited"
    assert audit_changes(accounts, member)[-1] == (
        "auth.user.reactivate",
        {"status": {"old": "deactivated", "new": "active"}},
    )
    again = command(api, admin_token, member.user_id, "reactivate")
    assert (again.status_code, again.json()["status"]) == (200, "active")
    assert len(audit_changes(accounts, member)) == 2


def test_an_org_admin_cannot_deactivate_themselves(
    api: TestClient, admin: tuple[Account, str]
) -> None:
    account, admin_token = admin
    response = command(api, admin_token, account.user_id, "deactivate")
    assert response.status_code == 409
    assert response.json()["detail"] == "You cannot deactivate your own account."
    assert can_act(api, admin_token)


@pytest.mark.parametrize("name", ["deactivate", "reactivate"])
def test_only_org_admins_change_status_and_only_in_their_organisation(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str], name: str
) -> None:
    account, admin_token = admin
    member = add_member(accounts, account.org_id, "employee")
    other = accounts.create()
    assert api.post(f"{USERS}/{member.user_id}/{name}").status_code == 401
    hr_token, _ = signed_in(api, add_member(accounts, account.org_id, "hr_manager"))
    assert command(api, hr_token, member.user_id, name).status_code == 403
    for user_id in (other.user_id, uuid.uuid4()):
        assert command(api, admin_token, user_id, name).status_code == 404
