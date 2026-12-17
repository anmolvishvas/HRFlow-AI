"""`/me`, the privacy notice and the acknowledgement check, against real Postgres
and Redis (API §3.2 step 4, §5.1; FR-CMP-01)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.auth import PRIVACY_NOTICE_VERSION
from app.core.permissions import Role, effective_permissions
from tests.integration.test_auth_sessions import (
    PASSWORD,
    Account,
    Accounts,
    accounts,
    api,
    fresh_ip_limit,
)
from tests.integration.test_password_recovery import NEW_PASSWORD, bearer, signed_in

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

ME, NOTICE, ACKNOWLEDGE = (
    "/api/v1/me",
    "/api/v1/privacy-notice",
    "/api/v1/privacy-notice/acknowledge",
)


def gated_route() -> str:
    # Any route outside /auth, /me and /privacy-notice: an unknown job is 404 once allowed.
    return f"/api/v1/jobs/{uuid.uuid4()}"


def acknowledgements(accounts: Accounts, account: Account) -> list[tuple[str, uuid.UUID]]:
    with accounts.tenant(account.org_id) as connection:
        rows = connection.execute(
            text(
                "SELECT notice_version, organisation_id FROM privacy_acknowledgements "
                "WHERE user_id = :u"
            ),
            {"u": account.user_id},
        )
        return [(row.notice_version, row.organisation_id) for row in rows]


def test_me_and_the_notice_need_a_signed_in_user(api: TestClient) -> None:
    assert api.get(ME).status_code == 401
    assert api.get(NOTICE).status_code == 401
    assert api.post(ACKNOWLEDGE, json={"notice_version": PRIVACY_NOTICE_VERSION}).status_code == 401


def test_me_describes_the_caller_from_the_database(api: TestClient, accounts: Accounts) -> None:
    account = accounts.create()
    access_token, _ = signed_in(api, account)

    response = api.get(ME, headers=bearer(access_token))

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    acknowledged_at = body["privacy_notice"].pop("acknowledged_at")
    assert acknowledged_at is not None
    expected_permissions = {
        key: sorted(scope.value for scope in scopes)
        for key, scopes in effective_permissions([Role.ORG_ADMIN]).items()
    }
    assert body == {
        "id": str(account.user_id),
        "email": account.email,
        "status": "active",
        "organisation": {"id": str(account.org_id), "name": "Login Org"},
        "roles": ["org_admin"],
        "permissions": expected_permissions,
        "employee_id": None,
        "privacy_notice": {"notice_version": PRIVACY_NOTICE_VERSION, "acknowledged": True},
        "password_change_required": False,
    }
    assert body["permissions"]["auth.user.manage"] == ["org"]


def test_until_the_notice_is_acknowledged_only_auth_me_and_the_notice_work(
    api: TestClient, accounts: Accounts
) -> None:
    account = accounts.create(acknowledged=False)
    access_token, _ = signed_in(api, account)
    headers = bearer(access_token)

    for blocked in (
        api.get(gated_route(), headers=headers),
        api.post(
            "/api/v1/users/invite",
            json={"email": "someone@example.test", "roles": ["employee"]},
            headers=headers,
        ),
    ):
        assert blocked.status_code == 403
        assert blocked.json()["type"].endswith("/privacy-ack-required")

    me = api.get(ME, headers=headers).json()
    assert me["privacy_notice"] == {
        "notice_version": PRIVACY_NOTICE_VERSION,
        "acknowledged": False,
        "acknowledged_at": None,
    }
    notice = api.get(NOTICE, headers=headers)
    assert notice.status_code == 200
    assert notice.json()["version"] == PRIVACY_NOTICE_VERSION
    assert notice.json()["acknowledged_at"] is None
    assert "Restricted data is never sent to AI models" in notice.json()["body"]
    # /auth/* is exempt too.
    change = api.post(
        "/api/v1/auth/password/change",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=headers,
    )
    assert change.status_code == 204


def test_acknowledging_opens_access_at_once_and_is_recorded_once(
    api: TestClient, accounts: Accounts
) -> None:
    account = accounts.create(acknowledged=False)
    access_token, _ = signed_in(api, account)
    headers = bearer(access_token)
    assert api.get(gated_route(), headers=headers).status_code == 403  # now cached as "not yet"

    body = {"notice_version": PRIVACY_NOTICE_VERSION}
    assert api.post(ACKNOWLEDGE, json=body, headers=headers).status_code == 204
    assert api.get(gated_route(), headers=headers).status_code == 404  # not after the 60 s cache

    assert api.post(ACKNOWLEDGE, json=body, headers=headers).status_code == 204
    assert acknowledgements(accounts, account) == [(PRIVACY_NOTICE_VERSION, account.org_id)]
    assert api.get(NOTICE, headers=headers).json()["acknowledged_at"] is not None
    assert api.get(ME, headers=headers).json()["privacy_notice"]["acknowledged"] is True


def test_only_the_current_notice_can_be_acknowledged(api: TestClient, accounts: Accounts) -> None:
    account = accounts.create(acknowledged=False)
    access_token, _ = signed_in(api, account)
    headers = bearer(access_token)

    stale = api.post(ACKNOWLEDGE, json={"notice_version": "2025-01-v0"}, headers=headers)
    assert stale.status_code == 409
    assert stale.json()["detail"].startswith("The privacy notice has changed.")
    assert api.post(ACKNOWLEDGE, json={"notice_version": ""}, headers=headers).status_code == 422
    assert acknowledgements(accounts, account) == []
    assert api.get(gated_route(), headers=headers).status_code == 403


def test_an_acknowledgement_of_an_older_notice_does_not_count(
    api: TestClient, accounts: Accounts
) -> None:
    account = accounts.create(acknowledged=False)
    with accounts.tenant(account.org_id) as connection:
        connection.execute(
            text(
                "INSERT INTO privacy_acknowledgements (organisation_id, user_id, notice_version) "
                "VALUES (:o, :u, '2025-01-v0')"
            ),
            {"o": account.org_id, "u": account.user_id},
        )
    access_token, _ = signed_in(api, account)
    assert api.get(gated_route(), headers=bearer(access_token)).status_code == 403
