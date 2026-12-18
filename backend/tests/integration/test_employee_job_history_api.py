"""Employee job history through the API, against real Postgres and Redis
(API §5.2, API-30; PRD FR-EMP-04, FR-PRED-02)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.integration.test_auth_sessions import Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import People
from tests.integration.test_employee_update_api import people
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

ENTRY = {
    "id", "effective_from", "department_id", "designation_id", "location_id", "manager_id",
    "employment_type", "change_reason", "recorded_by", "created_at",
}  # fmt: skip


def history(people: People, employee_id: object, token: str = "", query: str = "") -> Response:
    response: Response = people.api.get(
        f"{EMPLOYEES}/{employee_id}/job-history{query}",
        headers=bearer(token or people.hr_token),
    )
    return response


def transferred(people: People) -> tuple[str, str]:
    """An employee moved to a new department on 1 Mar 2026; returns (id, department)."""
    employee_id = people.employee()
    department = structure(people.api, people.hr_token)["department_id"]
    body = {
        "version": 1,
        "department_id": department,
        "change_reason": "transfer",
        "effective_from": "2026-03-01",
    }
    response = people.api.patch(
        f"{EMPLOYEES}/{employee_id}", json=body, headers=bearer(people.hr_token)
    )
    assert response.status_code == 200, response.text
    return employee_id, department


def test_hr_reads_the_history_newest_first(people: People) -> None:
    employee_id, department = transferred(people)

    response = history(people, employee_id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert all(set(item) == ENTRY for item in body["items"])
    assert [
        (item["change_reason"], item["effective_from"], item["department_id"])
        for item in body["items"]
    ] == [
        ("transfer", "2026-03-01", department),
        ("joining", "2026-01-05", people.places["department_id"]),
    ]


def test_the_history_is_paged(people: People) -> None:
    employee_id, _ = transferred(people)

    body = history(people, employee_id, query="?page=2&page_size=1").json()

    assert (body["total"], body["page"], body["page_size"]) == (2, 2, 1)
    assert [item["change_reason"] for item in body["items"]] == ["joining"]


def test_an_org_admin_reads_any_history(people: People) -> None:
    assert history(people, people.employee(), people.token("org_admin")).status_code == 200


def test_a_manager_reads_their_reporting_tree_only(people: People) -> None:
    lead = people.employee(work_email="lead@example.test", employee_code="E-LEAD")
    report = people.employee(work_email="rep@example.test", employee_code="E-REP", manager_id=lead)
    below = people.employee(work_email="low@example.test", employee_code="E-LOW", manager_id=report)
    other = people.employee(work_email="oth@example.test", employee_code="E-OTH")
    token = people.login_for(lead, "manager")

    assert history(people, report, token).status_code == 200
    assert history(people, below, token).status_code == 200
    assert history(people, other, token).status_code == 403
    assert history(people, lead, token).status_code == 403  # team scope excludes "own"


@pytest.mark.parametrize("role", ["recruiter", "employee"])
def test_other_roles_cannot_read_history(people: People, role: str) -> None:
    employee_id = people.employee()
    token = people.login_for(employee_id, role)

    assert history(people, employee_id, token).status_code == 403


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, people: People
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    assert history(people, other_id).status_code == 404
    assert history(people, uuid.uuid4()).status_code == 404


@pytest.mark.parametrize("query", ["?page=0", "?page_size=101", "?sort=-effective_from"])
def test_invalid_query_parameters_are_rejected(people: People, query: str) -> None:
    assert history(people, people.employee(), query=query).status_code == 422


def test_history_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.get(f"{EMPLOYEES}/{uuid.uuid4()}/job-history").status_code == 401
