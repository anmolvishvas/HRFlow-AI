"""Reading and changing organisation settings, against real Postgres and Redis
(API §5.2; PRD FR-EMP-01, FR-ADM-01; DATABASE §11.2)."""

import asyncio
import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import create_database
from app.modules.organisation import service
from app.modules.organisation.service import OrganisationDeps
from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, field_errors, signed_in

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

SETTINGS = "/api/v1/organisation/settings"

DEFAULT_RETENTION = {
    "rejected_candidates": 180,
    "exited_employee_restricted_data": 2922,
    "llm_debug_bodies": 7,
    "llm_call_logs": 365,
    "audit_logs": 730,
    "copilot_conversations": 365,
    "sent_emails": 30,
    "read_notifications": 180,
    "attrition_scores": 365,
    "finished_background_jobs": 90,
    "expired_tokens": 30,
}
DEFAULTS = {
    "timezone": "Asia/Kolkata",
    "currency": "INR",
    "financial_year_start_month": 4,
    "leave_year_start_month": 1,
    "working_days": [1, 2, 3, 4, 5],
    "full_day_min_minutes": 480,
    "half_day_min_minutes": 240,
    "lop_proration_method": "calendar_days",
    "retention_days": DEFAULT_RETENTION,
}


type CreateDefaults = Callable[[uuid.UUID], bool]


@pytest.fixture
def create_defaults(settings: Settings) -> CreateDefaults:
    """Tenant defaults through the service, as tenant creation makes them."""

    async def run(org_id: uuid.UUID) -> bool:
        db = create_database(settings)
        try:
            return await service.create_defaults(OrganisationDeps(db=db), org_id)
        finally:
            await db.dispose()

    return lambda org_id: asyncio.run(run(org_id))


def patch(api: TestClient, access_token: str, body: dict[str, object]) -> Response:
    response: Response = api.patch(SETTINGS, json=body, headers=bearer(access_token))
    return response


def without_updated_at(body: dict[str, object]) -> dict[str, object]:
    assert body.pop("updated_at")
    return body


def audit_entries(accounts: Accounts, org_id: uuid.UUID) -> list[tuple[object, object, object]]:
    with accounts.tenant(org_id) as connection:
        rows = connection.execute(
            text(
                "SELECT entity_id, actor_user_id, changes FROM audit_logs "
                "WHERE action = 'organisation.settings.update' ORDER BY id"
            )
        )
        return [(row.entity_id, row.actor_user_id, row.changes) for row in rows]


@pytest.fixture
def admin(
    api: TestClient, accounts: Accounts, create_defaults: CreateDefaults
) -> tuple[Account, str]:
    account = accounts.create()
    assert create_defaults(account.org_id)
    access_token, _ = signed_in(api, account)
    return account, access_token


# --- Defaults -----------------------------------------------------------------------


def test_defaults_are_created_once(
    api: TestClient,
    accounts: Accounts,
    admin: tuple[Account, str],
    create_defaults: CreateDefaults,
) -> None:
    account, access_token = admin

    assert not create_defaults(account.org_id)  # already there: nothing changes

    response = api.get(SETTINGS, headers=bearer(access_token))
    assert response.status_code == 200
    assert without_updated_at(response.json()) == DEFAULTS
    with accounts.tenant(account.org_id) as connection:
        ai = connection.execute(
            text(
                "SELECT ai_enabled, ai_features, ai_monthly_token_budget FROM organisation_settings"
            )
        ).one()
    assert tuple(ai) == (True, {}, 2_000_000)  # PRD D-16


# --- Read ---------------------------------------------------------------------------


def test_org_admins_and_hr_read_their_own_organisations_settings(
    api: TestClient,
    accounts: Accounts,
    admin: tuple[Account, str],
    create_defaults: CreateDefaults,
) -> None:
    account, admin_token = admin
    hr = add_member(accounts, account.org_id, "hr_manager")
    other_account = accounts.create()
    assert create_defaults(other_account.org_id)
    other_token, _ = signed_in(api, other_account)
    assert patch(api, other_token, {"timezone": "Europe/London"}).status_code == 200
    hr_token, _ = signed_in(api, hr)

    for access_token in (admin_token, hr_token):
        response = api.get(SETTINGS, headers=bearer(access_token))
        assert response.status_code == 200
        assert response.json()["timezone"] == "Asia/Kolkata"  # not the other tenant's


@pytest.mark.parametrize("role", ["employee", "manager", "recruiter"])
def test_other_roles_cannot_read_or_change_settings(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str], role: str
) -> None:
    account, _ = admin
    member_token, _ = signed_in(api, add_member(accounts, account.org_id, role))

    assert api.get(SETTINGS, headers=bearer(member_token)).status_code == 403
    assert patch(api, member_token, {"timezone": "Europe/London"}).status_code == 403


def test_settings_need_a_signed_in_user(api: TestClient) -> None:
    assert api.get(SETTINGS).status_code == 401
    assert api.patch(SETTINGS, json={"timezone": "Europe/London"}).status_code == 401


def test_an_organisation_without_settings_gets_404(api: TestClient, accounts: Accounts) -> None:
    access_token, _ = signed_in(api, accounts.create())  # created before tenant defaults
    assert api.get(SETTINGS, headers=bearer(access_token)).status_code == 404
    assert patch(api, access_token, {"timezone": "Europe/London"}).status_code == 404


# --- Change -------------------------------------------------------------------------


def test_an_org_admin_changes_settings_and_it_is_audited(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    retention = {**DEFAULT_RETENTION, "sent_emails": 60}

    response = patch(
        api,
        access_token,
        {
            "timezone": "Europe/London",
            "working_days": [6, 1, 2, 3, 4, 5],
            "lop_proration_method": "working_days",
            "retention_days": retention,
            "leave_year_start_month": 1,  # unchanged: not audited
        },
    )

    assert response.status_code == 200
    assert without_updated_at(response.json()) == {
        **DEFAULTS,
        "timezone": "Europe/London",
        "working_days": [1, 2, 3, 4, 5, 6],
        "lop_proration_method": "working_days",
        "retention_days": retention,
    }
    assert api.get(SETTINGS, headers=bearer(access_token)).json() == response.json()
    assert audit_entries(accounts, account.org_id) == [
        (
            str(account.org_id),
            account.user_id,
            {
                "timezone": {"old": "Asia/Kolkata", "new": "Europe/London"},
                "working_days": {"old": [1, 2, 3, 4, 5], "new": [1, 2, 3, 4, 5, 6]},
                "lop_proration_method": {"old": "calendar_days", "new": "working_days"},
                "retention_days": {"old": DEFAULT_RETENTION, "new": retention},
            },
        )
    ]
    with accounts.tenant(account.org_id) as connection:
        updated_by = connection.execute(
            text("SELECT updated_by FROM organisation_settings")
        ).scalar_one()
    assert updated_by == account.user_id


def test_sending_the_current_values_changes_nothing(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, access_token = admin
    before = api.get(SETTINGS, headers=bearer(access_token)).json()

    response = patch(
        api, access_token, {"timezone": "Asia/Kolkata", "working_days": [5, 4, 3, 2, 1]}
    )

    assert (response.status_code, response.json()) == (200, before)
    assert audit_entries(accounts, account.org_id) == []


def test_hr_cannot_change_settings(
    api: TestClient, accounts: Accounts, admin: tuple[Account, str]
) -> None:
    account, _ = admin
    hr_token, _ = signed_in(api, add_member(accounts, account.org_id, "hr_manager"))

    assert patch(api, hr_token, {"timezone": "Europe/London"}).status_code == 403
    assert audit_entries(accounts, account.org_id) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"timezone": "Mars/Olympus"}, [("timezone", "value_error")]),
        ({"timezone": None}, [("timezone", "value_error")]),
        ({"financial_year_start_month": 13}, [("financial_year_start_month", "less_than_equal")]),
        ({"leave_year_start_month": 0}, [("leave_year_start_month", "greater_than_equal")]),
        ({"working_days": []}, [("working_days", "too_short")]),
        ({"working_days": [1, 1]}, [("working_days", "value_error")]),
        ({"working_days": [0]}, [("working_days.0", "greater_than_equal")]),
        ({"full_day_min_minutes": 1441}, [("full_day_min_minutes", "less_than_equal")]),
        ({"lop_proration_method": "hours"}, [("lop_proration_method", "enum")]),
        (
            {"retention_days": {**DEFAULT_RETENTION, "audit_logs": 364}},
            [("retention_days.audit_logs", "greater_than_equal")],
        ),
        (
            {"retention_days": {**DEFAULT_RETENTION, "forever": 1}},
            [("retention_days.forever", "extra_forbidden")],
        ),
        ({"half_day_min_minutes": 480}, [("half_day_min_minutes", "half_day_not_shorter")]),
        ({"full_day_min_minutes": 240}, [("full_day_min_minutes", "half_day_not_shorter")]),
        (
            {"full_day_min_minutes": 300, "half_day_min_minutes": 300},
            [("half_day_min_minutes", "half_day_not_shorter")],
        ),
    ],
)
def test_changes_are_validated(
    api: TestClient,
    accounts: Accounts,
    admin: tuple[Account, str],
    body: dict[str, object],
    expected: list[tuple[str, str]],
) -> None:
    account, access_token = admin

    assert field_errors(patch(api, access_token, body)) == expected
    assert without_updated_at(api.get(SETTINGS, headers=bearer(access_token)).json()) == DEFAULTS
    assert audit_entries(accounts, account.org_id) == []
