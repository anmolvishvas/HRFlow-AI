"""Password forgot, reset and change over HTTP, against real Postgres, Redis and
Mailpit (API §5.1, §8; FR-AUTH-05)."""

import asyncio
import re
import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.core import email, ratelimit
from app.core.config import Settings
from app.core.db import create_database
from app.worker import EMAIL_RENDERERS
from tests.integration.test_auth_sessions import (
    PASSWORD,
    Account,
    Accounts,
    accounts,
    api,
    fresh_ip_limit,
    login,
    refresh_with,
)
from tests.integration.test_email_sender import MAILPIT_API

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

FORGOT, RESET, CHANGE = (
    "/api/v1/auth/password/forgot",
    "/api/v1/auth/password/reset",
    "/api/v1/auth/password/change",
)
NEW_PASSWORD = "copper-meadow-quartz"


@pytest.fixture(autouse=True)
def fresh_recovery_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every test client shares one IP; give each test its own recovery counters.
    suffix = uuid.uuid4().hex
    for name in ("RECOVERY_PER_IP", "RECOVERY_PER_EMAIL"):
        rule = getattr(ratelimit, name)
        monkeypatch.setattr(
            ratelimit,
            name,
            ratelimit.Rule(f"{rule.name}-{suffix}", rule.limit, rule.window_s, fail_closed=True),
        )


def deliver(settings: Settings) -> None:
    """Run the worker's email sender once, with the real templates."""

    async def run() -> None:
        db = create_database(settings)
        try:
            await email.send_due(db, settings, EMAIL_RENDERERS)
        finally:
            await db.dispose()

    asyncio.run(run())


def messages(to_email: str) -> list[dict[str, Any]]:
    """Every message Mailpit holds for `to_email` (matched ignoring case), oldest first."""
    with httpx.Client(base_url=MAILPIT_API) as client:
        found = client.get("/api/v1/search", params={"query": f"to:{to_email}"})
        found.raise_for_status()
        ids = [message["ID"] for message in reversed(found.json()["messages"])]
        return [client.get(f"/api/v1/message/{i}").json() for i in ids]


def inbox(to_email: str) -> list[str]:
    return [message["Text"] for message in messages(to_email)]


def reset_token(settings: Settings, to_email: str) -> str:
    deliver(settings)
    body = inbox(to_email)[-1]
    base = re.escape(str(settings.app_base_url).rstrip("/"))
    match = re.search(base + r"/reset-password#token=([A-Za-z0-9_-]+)\s", body)
    assert match, "no reset link in the email"
    return match.group(1)


def forgot(api: TestClient, address: str) -> Response:
    response: Response = api.post(FORGOT, json={"email": address})
    return response


def reset(api: TestClient, token: str, password: str = NEW_PASSWORD) -> Response:
    response: Response = api.post(RESET, json={"token": token, "new_password": password})
    return response


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def change(api: TestClient, access_token: str, current: str, new: str) -> Response:
    response: Response = api.post(
        CHANGE,
        json={"current_password": current, "new_password": new},
        headers=bearer(access_token),
    )
    return response


def signed_in(api: TestClient, account: Account) -> tuple[str, str]:
    """Log in; return the access token and the refresh token."""
    response = login(api, account.email)
    assert response.status_code == 200
    refresh_token = response.cookies.get("hrflow_refresh")
    assert refresh_token
    return response.json()["access_token"], refresh_token


def can_act(api: TestClient, access_token: str) -> bool:
    # Any authenticated route: an unknown job is 404 for a valid session, 401 otherwise.
    status: int = api.get(f"/api/v1/jobs/{uuid.uuid4()}", headers=bearer(access_token)).status_code
    assert status in (401, 404)
    return status == 404


def outbox_count(app_engine: Engine, org_id: uuid.UUID) -> int:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        count: int = connection.execute(text("SELECT count(*) FROM email_outbox")).scalar_one()
        return count


def field_errors(response: Response) -> list[tuple[str, str]]:
    assert response.status_code == 422
    assert response.json()["type"].endswith("/validation-error")
    return [(error["field"], error["code"]) for error in response.json()["errors"]]


# --- Forgot -------------------------------------------------------------------------


def test_forgot_emails_a_single_use_link_in_the_url_fragment(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    response = forgot(api, account.email.upper())  # matching ignores case
    assert (response.status_code, response.content) == (202, b"")

    token = reset_token(settings, account.email)
    [message] = messages(account.email)
    assert [to["Address"] for to in message["To"]] == [account.email]  # as stored
    body = message["Text"]
    assert "expires in 30 minutes" in body
    assert len(token) >= 43
    assert accounts.audit(account) == [("auth.password.reset_requested", "success")]


def test_forgot_answers_the_same_and_sends_nothing_without_an_active_account(
    api: TestClient, app_engine: Engine, accounts: Accounts
) -> None:
    invited = accounts.create(status="invited", password=None)
    deactivated = accounts.create(status="deactivated")
    suspended = accounts.create()
    accounts.suspend(suspended.org_id)
    addresses = [
        f"nobody-{uuid.uuid4().hex[:10]}@example.test",
        invited.email,
        deactivated.email,
        suspended.email,
    ]
    answers = {(r.status_code, r.content) for r in (forgot(api, a) for a in addresses)}
    assert answers == {(202, b"")}
    for account in (invited, deactivated, suspended):
        assert outbox_count(app_engine, account.org_id) == 0


def test_forgot_is_limited_per_email_whether_or_not_it_has_an_account(
    api: TestClient, accounts: Accounts, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lift the per-IP limit, so only the per-email one applies.
    ip_rule = ratelimit.Rule(f"test-recovery-ip-{uuid.uuid4().hex}", 100, 60, fail_closed=True)
    monkeypatch.setattr(ratelimit, "RECOVERY_PER_IP", ip_rule)
    account = accounts.create()
    unknown = f"nobody-{uuid.uuid4().hex[:10]}@example.test"
    for address in (account.email, unknown):
        assert [forgot(api, address).status_code for _ in range(3)] == [202] * 3
        limited = forgot(api, address)
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0


def test_forgot_is_limited_per_ip(api: TestClient) -> None:
    statuses = [
        forgot(api, f"n-{uuid.uuid4().hex[:10]}@example.test").status_code for _ in range(6)
    ]
    assert statuses == [202] * 5 + [429]


def test_forgot_validates_the_body(api: TestClient) -> None:
    assert field_errors(api.post(FORGOT, json={})) == [("email", "missing")]


# --- Reset --------------------------------------------------------------------------


def test_reset_sets_the_password_and_ends_every_session(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    access_token, refresh_token = signed_in(api, account)
    assert can_act(api, access_token)
    forgot(api, account.email)

    assert reset(api, reset_token(settings, account.email)).status_code == 204

    assert not can_act(api, access_token)  # at once, not after the 60 s cache
    assert refresh_with(api, settings, refresh_token).status_code == 401
    assert login(api, account.email, PASSWORD).status_code == 401
    assert login(api, account.email, NEW_PASSWORD).status_code == 200
    assert ("auth.password.reset", "success") in accounts.audit(account)


def test_a_reset_link_works_once(api: TestClient, settings: Settings, accounts: Accounts) -> None:
    account = accounts.create()
    forgot(api, account.email)
    token = reset_token(settings, account.email)
    assert reset(api, token).status_code == 204
    assert field_errors(reset(api, token, "another-fresh-password")) == [
        ("token", "invalid_or_expired")
    ]


def test_a_newer_reset_link_replaces_the_older_one(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    forgot(api, account.email)
    first = reset_token(settings, account.email)
    forgot(api, account.email)
    second = reset_token(settings, account.email)
    assert field_errors(reset(api, first)) == [("token", "invalid_or_expired")]
    assert reset(api, second).status_code == 204


def test_an_expired_or_unknown_reset_link_is_rejected(
    api: TestClient, settings: Settings, owner_engine: Engine, accounts: Accounts
) -> None:
    account = accounts.create()
    forgot(api, account.email)
    token = reset_token(settings, account.email)
    with owner_engine.begin() as connection:
        # The owner reaches user_tokens through its auth_definer policy.
        connection.execute(
            text(
                "UPDATE user_tokens SET expires_at = now() - interval '1 second' WHERE user_id = :u"
            ),
            {"u": account.user_id},
        )
    assert field_errors(reset(api, token)) == [("token", "invalid_or_expired")]
    assert field_errors(reset(api, "not-a-real-token")) == [("token", "invalid_or_expired")]
    assert login(api, account.email, PASSWORD).status_code == 200


@pytest.mark.parametrize(
    ("password", "code"),
    [("short-pw", "too_short"), ("password123", "too_common"), ("x" * 129, "too_long")],
)
def test_reset_applies_the_password_policy_and_keeps_the_link(
    api: TestClient, settings: Settings, accounts: Accounts, password: str, code: str
) -> None:
    account = accounts.create()
    forgot(api, account.email)
    token = reset_token(settings, account.email)
    assert field_errors(reset(api, token, password)) == [("new_password", code)]
    assert reset(api, token).status_code == 204


def test_a_user_deactivated_after_asking_cannot_reset(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    forgot(api, account.email)
    token = reset_token(settings, account.email)
    accounts.set_status(account, "deactivated")
    assert field_errors(reset(api, token)) == [("token", "invalid_or_expired")]


def test_reset_is_limited_per_ip(api: TestClient) -> None:
    statuses = [reset(api, f"guess-{n}").status_code for n in range(6)]
    assert statuses == [422] * 5 + [429]


# --- Change -------------------------------------------------------------------------


def test_change_needs_a_signed_in_user(api: TestClient) -> None:
    response = api.post(CHANGE, json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert response.status_code == 401


def test_change_sets_the_password_and_ends_every_session(
    api: TestClient, settings: Settings, accounts: Accounts
) -> None:
    account = accounts.create()
    access_token, refresh_token = signed_in(api, account)

    assert change(api, access_token, PASSWORD, NEW_PASSWORD).status_code == 204

    assert not can_act(api, access_token)
    assert refresh_with(api, settings, refresh_token).status_code == 401
    assert login(api, account.email, PASSWORD).status_code == 401
    assert login(api, account.email, NEW_PASSWORD).status_code == 200
    assert ("auth.password.change", "success") in accounts.audit(account)


def test_change_with_the_wrong_current_password_is_rejected_and_audited(
    api: TestClient, accounts: Accounts
) -> None:
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    response = change(api, access_token, "not-my-password", NEW_PASSWORD)
    assert field_errors(response) == [("current_password", "incorrect")]
    assert ("auth.password.change", "failed") in accounts.audit(account)
    assert can_act(api, access_token)
    assert login(api, account.email, PASSWORD).status_code == 200


def test_change_applies_the_password_policy(api: TestClient, accounts: Accounts) -> None:
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    assert field_errors(change(api, access_token, PASSWORD, "qwerty12345")) == [
        ("new_password", "too_common")
    ]
    assert login(api, account.email, PASSWORD).status_code == 200
