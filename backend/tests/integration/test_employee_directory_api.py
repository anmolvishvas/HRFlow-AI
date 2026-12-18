"""The employee directory through the API, against real Postgres and Redis
(API §2.6, §5.2, API-25; PRD FR-EMP-08)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.integration.test_auth_sessions import Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import DIRECTORY, People, people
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

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "people", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")


def listing(people: People, token: str, *params: tuple[str, object]) -> Response:
    response: Response = people.api.get(EMPLOYEES, params=list(params), headers=bearer(token))
    return response


def page(people: People, token: str, *params: tuple[str, object]) -> dict[str, object]:
    response = listing(people, token, *params)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def names(people: People, token: str, *params: tuple[str, object]) -> list[str]:
    items = page(people, token, *params)["items"]
    assert isinstance(items, list)
    return [f"{item['first_name']} {item['last_name']}" for item in items]


@pytest.fixture
def team(people: People) -> dict[str, str]:
    """Four employees: name -> id. Two departments; Meera reports to Asha."""
    second = structure(people.api, people.hr_token)
    asha = people.employee(
        first_name="Asha", last_name="Patel", date_of_joining="2026-03-01",
        work_email="asha.patel@example.test",
    )  # fmt: skip
    ids = {
        "Asha Patel": asha,
        "Meera Shah": people.employee(
            first_name="Meera", last_name="Shah", date_of_joining="2026-01-05",
            work_email="meera.shah@example.test", manager_id=asha,
        ),
        "Zubin Mehta": people.employee(
            first_name="Zubin", last_name="Mehta", date_of_joining="2026-02-10",
            work_email="zubin.mehta@example.test",
            **{key: second[key] for key in ("department_id", "location_id")},
        ),
        "dev Rao": people.employee(
            first_name="dev", last_name="Rao", date_of_joining="2026-04-20",
            employee_code="SPECIAL_1", work_email="dev.rao@example.test",
        ),
    }  # fmt: skip
    for employee_id in ids.values():
        people.set_status(employee_id, "active")
    return ids


# --- Listing and sorting --------------------------------------------------------------


def test_the_directory_lists_directory_fields_sorted_by_name(
    people: People, team: dict[str, str]
) -> None:
    body = page(people, people.hr_token)

    assert (body["page"], body["page_size"], body["total"]) == (1, 25, 4)
    items = body["items"]
    assert isinstance(items, list)
    # HR too: no hints, no phone; the manager's name is added for lists (API-32).
    assert all(set(item) == DIRECTORY | {"manager_name"} for item in items)
    assert names(people, people.hr_token) == ["Asha Patel", "dev Rao", "Meera Shah", "Zubin Mehta"]


def test_each_row_carries_its_managers_name(people: People, team: dict[str, str]) -> None:
    items = page(people, people.token("employee"))["items"]
    assert isinstance(items, list)

    managers = {f"{item['first_name']} {item['last_name']}": item["manager_name"] for item in items}

    assert managers == {
        "Asha Patel": None,
        "Meera Shah": "Asha Patel",
        "Zubin Mehta": None,
        "dev Rao": None,
    }


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("-name", ["Zubin Mehta", "Meera Shah", "dev Rao", "Asha Patel"]),
        ("date_of_joining", ["Meera Shah", "Zubin Mehta", "Asha Patel", "dev Rao"]),
        ("-date_of_joining", ["dev Rao", "Asha Patel", "Zubin Mehta", "Meera Shah"]),
    ],
)
def test_the_directory_sorts(
    people: People, team: dict[str, str], sort: str, expected: list[str]
) -> None:
    assert names(people, people.hr_token, ("sort", sort)) == expected


def test_the_directory_is_paged(people: People, team: dict[str, str]) -> None:
    second = page(people, people.hr_token, ("page", 2), ("page_size", 3))
    items = second["items"]
    assert isinstance(items, list)
    assert (second["total"], len(items)) == (4, 1)
    assert page(people, people.hr_token, ("page", 3), ("page_size", 3))["items"] == []


# --- Search and filters ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("asha", ["Asha Patel"]),
        ("PATEL", ["Asha Patel"]),
        ("a pat", ["Asha Patel"]),  # across first and last name
        ("special_1", ["dev Rao"]),  # employee code
        ("dev.rao@", ["dev Rao"]),  # work email
        ("sh", ["Asha Patel", "Meera Shah"]),
        ("a_h", []),  # "_" is a literal underscore: as a wildcard it would match "Asha"
        ("%a", []),  # "%" is literal too
    ],
)
def test_q_searches_names_codes_and_emails(
    people: People, team: dict[str, str], term: str, expected: list[str]
) -> None:
    assert names(people, people.hr_token, ("q", term)) == expected


def test_filters_match_any_of_their_values_and_combine(
    people: People, team: dict[str, str]
) -> None:
    token = people.hr_token
    zubin = team["Zubin Mehta"]
    department = page(people, token, ("q", "zubin"))["items"]
    assert isinstance(department, list)
    zubin_department = department[0]["department_id"]

    assert names(people, token, ("department_id", zubin_department)) == ["Zubin Mehta"]
    assert names(people, token, ("manager_id", team["Asha Patel"])) == ["Meera Shah"]
    assert (
        names(
            people, token, ("manager_id", team["Asha Patel"]), ("department_id", zubin_department)
        )
        == []
    )
    both_departments = [
        ("department_id", zubin_department),
        ("department_id", people.places["department_id"]),
    ]
    assert len(names(people, token, *both_departments)) == 4
    first_place = [
        ("location_id", people.places["location_id"]),
        ("designation_id", people.places["designation_id"]),
    ]
    assert names(people, token, *first_place) == ["Asha Patel", "dev Rao", "Meera Shah"]
    assert names(people, token, *first_place, ("q", "zubin")) == []

    people.set_status(zubin, "notice")
    assert names(people, token, ("status", "notice")) == ["Zubin Mehta"]
    assert len(names(people, token, ("status", "notice"), ("status", "active"))) == 4


def test_the_employee_role_lists_active_and_notice_colleagues_only(
    people: People, team: dict[str, str]
) -> None:
    people.set_status(team["Meera Shah"], "notice")
    people.set_status(team["Zubin Mehta"], "exited")
    people.employee(first_name="Nina", last_name="Kapoor")  # onboarding
    token = people.token("employee")

    assert names(people, token) == ["Asha Patel", "dev Rao", "Meera Shah"]
    assert names(people, token, ("status", "exited")) == []
    assert names(people, token, ("status", "exited"), ("status", "notice")) == ["Meera Shah"]
    assert page(people, token, ("status", "onboarding"))["total"] == 0
    assert len(names(people, people.token("recruiter"))) == 5


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager", "employee"])
def test_every_role_reads_the_directory(people: People, team: dict[str, str], role: str) -> None:
    assert len(names(people, people.token(role))) == 4


def test_another_organisations_employees_are_not_listed(
    api: TestClient, accounts: Accounts, people: People, team: dict[str, str]
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    create(api, other_token, new_body(structure(api, other_token), first_name="Outsider"))

    assert len(names(people, people.hr_token)) == 4
    assert names(people, people.hr_token, ("q", "outsider")) == []
    assert names(people, other_token) == ["Outsider Patel"]


# --- Validation and sign-in -----------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ([("q", "a")], [("q", "string_too_short")]),
        ([("q", "a" * 101)], [("q", "string_too_long")]),
        ([("department_id", "nope")], [("department_id.0", "uuid_parsing")]),
        ([("status", "retired")], [("status.0", "enum")]),
        ([("sort", "email")], [("sort", "enum")]),
        ([("page_size", "101")], [("page_size", "less_than_equal")]),
    ],
)
def test_the_directory_validates_its_parameters(
    people: People, params: list[tuple[str, object]], expected: list[tuple[str, str]]
) -> None:
    assert field_errors(listing(people, people.hr_token, *params)) == expected


def test_the_directory_refuses_unknown_parameters(people: People) -> None:
    response = listing(people, people.hr_token, ("salary", "1"))
    assert response.status_code == 422


def test_the_directory_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.get(EMPLOYEES).status_code == 401
    assert api.get(EMPLOYEES, params={"q": str(uuid.uuid4())}).status_code == 401
