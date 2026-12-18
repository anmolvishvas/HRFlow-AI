"""HR changes to employees through the API, against real Postgres and Redis
(API §5.2, API-27; PRD FR-EMP-03, FR-EMP-05; DATABASE §5.3, DB-19)."""

import uuid
from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import People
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
from tests.integration.test_password_recovery import bearer, field_errors, signed_in
from tests.isolation.factories import make_organisation_settings

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")

# Far from any real "today", so the date rules do not depend on when tests run.
JOINED = "2026-01-05"
FUTURE = "2999-06-01"


@pytest.fixture
def people(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> People:
    with accounts.tenant(hr[0].org_id) as connection:
        make_organisation_settings(connection, hr[0].org_id)  # its timezone sets "today"
    return People(api, accounts, hr, places)


def patch(
    people: People, employee_id: object, body: Mapping[str, object], token: str = ""
) -> Response:
    response: Response = people.api.patch(
        f"{EMPLOYEES}/{employee_id}",
        json={"version": 1, **body},
        headers=bearer(token or people.hr_token),
    )
    return response


def history(people: People, employee_id: object) -> list[tuple[str, str, str]]:
    with people.accounts.tenant(people.org_id) as connection:
        rows = connection.execute(
            text("""
                SELECT change_reason, effective_from::text, department_id::text
                FROM employee_job_history WHERE employee_id = :id
                ORDER BY effective_from, created_at
            """),
            {"id": employee_id},
        )
        return [(row[0], row[1], row[2]) for row in rows]


def update_audits(people: People) -> list[dict[str, object]]:
    with people.accounts.tenant(people.org_id) as connection:
        rows = connection.execute(
            text("SELECT changes FROM audit_logs WHERE action = 'employees.employee.update'")
        ).scalars()
        return list(rows)


def codes(response: Response) -> dict[str, str]:
    assert response.status_code == 422, response.text
    return dict(field_errors(response))


# --- Personal and job changes ---------------------------------------------------------


def test_hr_changes_personal_fields_without_a_job_history_entry(people: People) -> None:
    employee_id = people.employee()

    response = patch(people, employee_id, {"last_name": "  Shah ", "phone": "+91 98250 12345"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["last_name"], body["phone"], body["version"]) == ("Shah", "+919825012345", 2)
    assert [entry[0] for entry in history(people, employee_id)] == ["joining"]
    assert update_audits(people) == [
        {
            "last_name": {"old": "Patel", "new": "Shah"},
            "phone": {"old": None, "new": "+919825012345"},
        }
    ]


def test_a_job_change_appends_history_with_its_reason_and_date(people: People) -> None:
    employee_id = people.employee()
    moved_to = structure(people.api, people.hr_token)["department_id"]

    response = patch(
        people,
        employee_id,
        {"department_id": moved_to, "change_reason": "transfer", "effective_from": "2026-03-01"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["department_id"] == moved_to
    assert history(people, employee_id) == [
        ("joining", JOINED, people.places["department_id"]),
        ("transfer", "2026-03-01", moved_to),
    ]
    assert update_audits(people)[0]["job_change"] == {
        "change_reason": "transfer",
        "effective_from": "2026-03-01",
    }


def test_a_same_day_mistake_is_corrected_with_a_second_entry(people: People) -> None:
    employee_id = people.employee()
    first, second = (structure(people.api, people.hr_token)["department_id"] for _ in range(2))
    move = {"change_reason": "transfer", "effective_from": "2026-03-01"}

    assert patch(people, employee_id, {"department_id": first, **move}).status_code == 200
    correction = {"department_id": second, "change_reason": "correction", "version": 2}
    response = patch(people, employee_id, {**correction, "effective_from": "2026-03-01"})

    assert response.status_code == 200, response.text
    assert [entry[0] for entry in history(people, employee_id)] == [
        "joining",
        "transfer",
        "correction",
    ]


def test_an_onboarding_employee_is_corrected_on_their_future_joining_date(
    people: People,
) -> None:
    employee_id = people.employee(date_of_joining=FUTURE)
    body = {"employment_type": "contract", "change_reason": "correction"}

    assert codes(patch(people, employee_id, {**body, "effective_from": "2999-06-02"})) == {
        "effective_from": "in_future"
    }
    assert patch(people, employee_id, {**body, "effective_from": FUTURE}).status_code == 200


def test_sending_the_current_values_changes_nothing(people: People) -> None:
    employee_id = people.employee()

    response = patch(people, employee_id, {"first_name": "Asha", "employment_type": "full_time"})

    assert response.status_code == 200
    assert response.json()["version"] == 1
    assert update_audits(people) == []


# --- Validation -----------------------------------------------------------------------


def test_a_job_change_needs_a_reason_and_a_date(people: People) -> None:
    employee_id = people.employee()

    assert codes(patch(people, employee_id, {"employment_type": "contract"})) == {
        "change_reason": "required",
        "effective_from": "required",
    }
    assert codes(
        patch(people, employee_id, {"phone": "+919825012345", "change_reason": "promotion"})
    ) == {"change_reason": "no_job_change"}


@pytest.mark.parametrize(
    ("effective_from", "code"),
    [("2026-01-04", "before_latest_change"), ("2999-01-01", "in_future")],
)
def test_the_effective_date_is_between_the_latest_change_and_today(
    people: People, effective_from: str, code: str
) -> None:
    employee_id = people.employee()
    body = {"employment_type": "contract", "change_reason": "correction"}

    response = patch(people, employee_id, {**body, "effective_from": effective_from})

    assert codes(response) == {"effective_from": code}
    assert history(people, employee_id)[-1][0] == "joining"


def test_a_manager_cannot_be_the_employee_or_below_them(people: People) -> None:
    # FR-EMP-05: top <- middle <- bottom.
    top = people.employee(work_email="top@example.test", employee_code="E-TOP")
    middle = people.employee(work_email="mid@example.test", employee_code="E-MID", manager_id=top)
    bottom = people.employee(
        work_email="bot@example.test", employee_code="E-BOT", manager_id=middle
    )
    change = {"change_reason": "manager_change", "effective_from": "2026-03-01"}

    for manager, code in ((top, "own_manager"), (middle, "cycle"), (bottom, "cycle")):
        response = patch(people, top, {"manager_id": manager, **change})
        assert codes(response) == {"manager_id": code}
    assert patch(people, bottom, {"manager_id": top, **change}).status_code == 200


def test_unusable_references_and_dates_are_field_errors(people: People) -> None:
    employee_id = people.employee()
    exited = people.employee(work_email="gone@example.test", employee_code="E-GONE")
    people.set_status(exited, "exited")
    body = {
        "location_id": str(uuid.uuid4()),
        "manager_id": exited,
        "probation_end_date": "2025-12-31",
        "change_reason": "transfer",
        "effective_from": "2026-03-01",
    }

    assert codes(patch(people, employee_id, body)) == {
        "location_id": "not_found",
        "manager_id": "not_found",
        "probation_end_date": "before_joining",
    }


@pytest.mark.parametrize(
    "body",
    [{"first_name": None}, {"department_id": None}, {"employee_code": "E-NEW"}, {"version": 0}],
)
def test_invalid_bodies_are_rejected(people: People, body: dict[str, object]) -> None:
    assert patch(people, people.employee(), body).status_code == 422


# --- Conflicts, access and sign-in ----------------------------------------------------


def test_a_stale_version_or_an_exited_employee_is_a_conflict(people: People) -> None:
    employee_id = people.employee()

    assert patch(people, employee_id, {"last_name": "Shah", "version": 2}).status_code == 409
    people.set_status(employee_id, "exited")
    assert patch(people, employee_id, {"last_name": "Shah"}).status_code == 409
    assert update_audits(people) == []


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager", "employee"])
def test_other_roles_cannot_change_employees(people: People, role: str) -> None:
    response = patch(people, people.employee(), {"last_name": "Shah"}, people.token(role))

    assert response.status_code == 403


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, people: People
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    assert patch(people, other_id, {"last_name": "Shah"}).status_code == 404
    assert patch(people, uuid.uuid4(), {"last_name": "Shah"}).status_code == 404


def test_a_change_needs_a_signed_in_user(api: TestClient) -> None:
    response = api.patch(f"{EMPLOYEES}/{uuid.uuid4()}", json={"version": 1})

    assert response.status_code == 401


# --- The employee's own contact details (FR-EMP-07, API-28) ---------------------------

CONTACT = {"name": "Ravi Patel", "relation": "Brother", "phone": "+919825012345"}


def revealed_contact(people: People, employee_id: str) -> Response:
    response: Response = people.api.post(
        f"{EMPLOYEES}/{employee_id}/sensitive/emergency_contact/reveal",
        headers=bearer(people.hr_token),
    )
    return response


def test_an_employee_changes_their_own_phone_and_emergency_contact(people: People) -> None:
    employee_id = people.employee()
    token = people.login_for(employee_id, "employee")

    response = patch(
        people, employee_id, {"phone": "+919825099999", "emergency_contact": CONTACT}, token
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["view"], body["phone"], body["version"]) == ("self", "+919825099999", 2)
    assert "emergency_contact" in body["sensitive"]["recorded"]
    assert revealed_contact(people, employee_id).json()["value"] == CONTACT
    assert update_audits(people) == [
        {"phone": {"old": None, "new": "+919825099999"}, "emergency_contact": "changed"}
    ]


def test_an_emergency_contact_change_alone_bumps_the_version_and_null_clears_it(
    people: People,
) -> None:
    employee_id = people.employee()
    token = people.login_for(employee_id, "employee")

    assert patch(people, employee_id, {"emergency_contact": CONTACT}, token).json()["version"] == 2
    same = patch(people, employee_id, {"emergency_contact": CONTACT, "version": 2}, token)
    assert same.json()["version"] == 2  # unchanged: no new version, no audit
    cleared = patch(people, employee_id, {"emergency_contact": None, "version": 2}, token)

    assert cleared.json()["version"] == 3
    assert revealed_contact(people, employee_id).status_code == 404
    assert len(update_audits(people)) == 2


@pytest.mark.parametrize(
    "body", [{"last_name": "Shah"}, {"employment_type": "contract"}, {"change_reason": "transfer"}]
)
def test_an_employee_cannot_change_other_fields_of_their_own(
    people: People, body: dict[str, object]
) -> None:
    employee_id = people.employee()
    token = people.login_for(employee_id, "employee")

    assert patch(people, employee_id, {"phone": "+919825099999", **body}, token).status_code == 403
    assert update_audits(people) == []


def test_an_employee_cannot_change_a_colleague(people: People) -> None:
    own_id = people.employee(work_email="own@example.test", employee_code="E-OWN")
    colleague_id = people.employee(work_email="col@example.test", employee_code="E-COL")
    token = people.login_for(own_id, "employee")

    assert patch(people, colleague_id, {"phone": "+919825099999"}, token).status_code == 403


def test_a_manager_without_the_employee_role_cannot_change_their_own_contact(
    people: People,
) -> None:
    employee_id = people.employee()
    token = people.login_for(employee_id, "manager")

    assert patch(people, employee_id, {"phone": "+919825099999"}, token).status_code == 403
