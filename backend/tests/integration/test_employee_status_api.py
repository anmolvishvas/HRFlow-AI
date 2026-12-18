"""Employee lifecycle transitions through the API, against real Postgres and Redis
(API §5.2, API-29; PRD FR-EMP-04, H1, FR-EMP-12, FR-AUTH-09)."""

import uuid
from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import People
from tests.integration.test_employee_update_api import FUTURE, codes, people
from tests.integration.test_employees_api import (
    EMPLOYEES,
    admin,
    create,
    hr,
    new_body,
    places,
    structure,
)
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, signed_in

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "people", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")

# Before any real "today" and after the 2026-01-05 joining date.
LAST_DAY = "2026-06-30"
EXIT = {"exit_date": LAST_DAY, "exit_reason": "  Moved to another city "}


def change(
    people: People, employee_id: object, body: Mapping[str, object], token: str = ""
) -> Response:
    response: Response = people.api.post(
        f"{EMPLOYEES}/{employee_id}/status",
        json={"version": 1, **body},
        headers=bearer(token or people.hr_token),
    )
    return response


def active_employee(people: People, **overrides: object) -> str:
    employee_id = people.employee(**overrides)
    assert change(people, employee_id, {"status": "active"}).status_code == 200
    return employee_id


def audits(people: People, action: str) -> list[dict[str, object]]:
    with people.accounts.tenant(people.org_id) as connection:
        rows = connection.execute(
            text("SELECT changes FROM audit_logs WHERE action = :a ORDER BY id"), {"a": action}
        ).scalars()
        return list(rows)


# --- Transitions ----------------------------------------------------------------------


def test_hr_makes_an_onboarding_employee_active(people: People) -> None:
    employee_id = people.employee()

    response = change(people, employee_id, {"status": "active"})

    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["version"]) == ("active", 2)
    assert audits(people, "employees.employee.status_change") == [
        {"status": {"old": "onboarding", "new": "active"}}
    ]


def test_an_employee_is_not_made_active_before_joining(people: People) -> None:
    employee_id = people.employee(date_of_joining=FUTURE)

    assert codes(change(people, employee_id, {"status": "active"})) == {"status": "before_joining"}


def test_notice_keeps_its_planned_exit_until_withdrawn(people: People) -> None:
    employee_id = active_employee(people)
    notice = {"status": "notice", "exit_date": FUTURE, "exit_reason": "Higher studies"}

    response = change(people, employee_id, {**notice, "version": 2})

    assert response.status_code == 200, response.text
    assert (response.json()["exit_date"], response.json()["exit_reason"]) == (
        FUTURE,
        "Higher studies",
    )
    withdrawn = change(people, employee_id, {"status": "active", "version": 3})
    assert withdrawn.status_code == 200
    assert (withdrawn.json()["exit_date"], withdrawn.json()["exit_reason"]) == (None, None)


def test_exit_from_notice_uses_the_planned_reason_and_needs_a_past_last_day(
    people: People,
) -> None:
    employee_id = active_employee(people)
    notice = {"status": "notice", "exit_date": FUTURE, "exit_reason": "Higher studies"}
    assert change(people, employee_id, {**notice, "version": 2}).status_code == 200

    planned = change(people, employee_id, {"status": "exited", "version": 3})
    assert codes(planned) == {"exit_date": "in_future"}
    response = change(
        people, employee_id, {"status": "exited", "exit_date": LAST_DAY, "version": 3}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["exit_date"], body["exit_reason"]) == (
        "exited",
        LAST_DAY,
        "Higher studies",
    )


def test_exiting_ends_the_employees_login_at_once(people: People) -> None:
    employee_id = active_employee(people)
    token = people.login_for(employee_id, "employee")
    assert people.status_code(token, employee_id) == 200

    response = change(people, employee_id, {"status": "exited", **EXIT, "version": 2})

    assert response.status_code == 200, response.text
    assert response.json()["exit_reason"] == "Moved to another city"
    assert people.status_code(token, employee_id) == 401
    with people.accounts.tenant(people.org_id) as connection:
        status = connection.execute(
            text(
                "SELECT u.status FROM users u JOIN employees e ON e.user_id = u.id WHERE e.id = :id"
            ),
            {"id": employee_id},
        ).scalar_one()
    assert status == "deactivated"
    assert audits(people, "auth.user.deactivate") == [
        {"status": {"old": "active", "new": "deactivated"}}
    ]
    assert audits(people, "employees.employee.status_change")[-1] == {
        "status": {"old": "active", "new": "exited"},
        "exit_date": {"old": None, "new": LAST_DAY},
        "exit_reason": "changed",
    }


def test_asking_for_the_current_status_changes_nothing(people: People) -> None:
    employee_id = active_employee(people)

    response = change(people, employee_id, {"status": "active", "version": 1})

    assert (response.status_code, response.json()["version"]) == (200, 2)
    assert len(audits(people, "employees.employee.status_change")) == 1


# --- Validation and conflicts ---------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"status": "exited"}, {"exit_date": "required", "exit_reason": "required"}),
        ({"status": "notice", **EXIT}, {"exit_date": "in_past"}),
        ({"status": "exited", **EXIT, "exit_date": "2025-12-31"}, {"exit_date": "before_joining"}),
        ({"status": "exited", **EXIT, "exit_date": FUTURE}, {"exit_date": "in_future"}),
    ],
)
def test_exit_details_are_checked(
    people: People, body: dict[str, object], expected: dict[str, str]
) -> None:
    employee_id = active_employee(people)

    assert codes(change(people, employee_id, {**body, "version": 2})) == expected


def test_exit_details_are_refused_when_making_active(people: People) -> None:
    employee_id = people.employee()

    response = change(people, employee_id, {"status": "active", "exit_reason": "Typo"})

    assert codes(response) == {"exit_reason": "not_allowed"}


@pytest.mark.parametrize("status", ["onboarding", "unknown"])
def test_only_listed_statuses_can_be_asked_for(people: People, status: str) -> None:
    assert change(people, people.employee(), {"status": status}).status_code == 422


def test_invalid_transitions_and_stale_versions_are_conflicts(people: People) -> None:
    onboarding = people.employee(work_email="new@example.test", employee_code="E-NEW")
    exited = active_employee(people)
    assert change(people, exited, {"status": "exited", **EXIT, "version": 2}).status_code == 200

    assert change(people, onboarding, {"status": "notice", **EXIT}).status_code == 409
    assert change(people, onboarding, {"status": "exited", **EXIT}).status_code == 409
    assert change(people, exited, {"status": "active", "version": 3}).status_code == 409
    assert change(people, onboarding, {"status": "active", "version": 2}).status_code == 409


def test_hr_cannot_exit_their_own_record(people: People, hr: tuple[Account, str]) -> None:
    employee_id = active_employee(people)
    with people.accounts.tenant(people.org_id) as connection:
        connection.execute(
            text("UPDATE employees SET user_id = :u WHERE id = :e"),
            {"u": hr[0].user_id, "e": employee_id},
        )

    response = change(people, employee_id, {"status": "exited", **EXIT, "version": 2})

    assert response.status_code == 409


# --- Access and sign-in ---------------------------------------------------------------


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager", "employee"])
def test_other_roles_cannot_change_status(people: People, role: str) -> None:
    response = change(people, people.employee(), {"status": "active"}, people.token(role))

    assert response.status_code == 403


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, people: People
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    assert change(people, other_id, {"status": "active"}).status_code == 404
    assert change(people, uuid.uuid4(), {"status": "active"}).status_code == 404


def test_a_status_change_needs_a_signed_in_user(api: TestClient) -> None:
    response = api.post(f"{EMPLOYEES}/{uuid.uuid4()}/status", json={"status": "active"})

    assert response.status_code == 401
