"""Role-shaped employee profiles through the API, against real Postgres and Redis
(API §2, §5.2, API-24; PRD FR-EMP-06, §14)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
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

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")

DIRECTORY = {
    "view", "id", "employee_code", "first_name", "last_name", "work_email", "department_id",
    "designation_id", "location_id", "manager_id", "employment_type", "status",
}  # fmt: skip
PROFILE = DIRECTORY | {"phone", "date_of_joining", "probation_end_date", "exit_date", "version"}
SELF = PROFILE | {"sensitive"}
HR_VIEW = PROFILE | {"exit_reason", "user_id", "created_at", "updated_at", "sensitive"}
SENSITIVE = {"pan": "ABCDE1234F", "bank_account": "001234567890"}


class People:
    """Employees of one organisation, created through the API by its HR Manager."""

    def __init__(
        self, api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
    ) -> None:
        self.api, self.accounts, self.places = api, accounts, places
        self.org_id, self.hr_token = hr[0].org_id, hr[1]

    def employee(self, **overrides: object) -> str:
        response = create(self.api, self.hr_token, new_body(self.places, **overrides))
        assert response.status_code == 201
        employee_id: str = response.json()["id"]
        return employee_id

    def login_for(self, employee_id: str, role: str) -> str:
        """Give the employee a login with `role`; returns its access token."""
        member = add_member(self.accounts, self.org_id, role)
        with self.accounts.tenant(self.org_id) as connection:
            connection.execute(
                text("UPDATE employees SET user_id = :u WHERE id = :e"),
                {"u": member.user_id, "e": employee_id},
            )
        token, _ = signed_in(self.api, member)
        return token

    def token(self, role: str) -> str:
        token, _ = signed_in(self.api, add_member(self.accounts, self.org_id, role))
        return token

    def set_status(self, employee_id: str, status: str) -> None:
        with self.accounts.tenant(self.org_id) as connection:
            connection.execute(
                text("""
                    UPDATE employees SET status = :s,
                           exit_date = CASE WHEN :s = 'exited' THEN DATE '2026-06-30' END
                    WHERE id = :e
                """),
                {"s": status, "e": employee_id},
            )

    def get(self, token: str, employee_id: object) -> dict[str, object]:
        response = self.api.get(f"{EMPLOYEES}/{employee_id}", headers=bearer(token))
        assert response.status_code == 200, response.text
        body: dict[str, object] = response.json()
        return body

    def status_code(self, token: str, employee_id: object) -> int:
        response: Response = self.api.get(f"{EMPLOYEES}/{employee_id}", headers=bearer(token))
        return response.status_code


@pytest.fixture
def people(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> People:
    return People(api, accounts, hr, places)


# --- Views by role --------------------------------------------------------------------


def test_hr_sees_every_field_with_hints(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE, phone="+919876543210")

    body = people.get(people.hr_token, employee_id)

    assert set(body) == HR_VIEW
    assert (body["view"], body["phone"], body["exit_reason"]) == ("hr", "+919876543210", None)
    assert body["sensitive"] == {
        "pan_hint": "234F",
        "uan_hint": None,
        "esi_hint": None,
        "bank_account_hint": "7890",
        "recorded": ["pan", "bank_account"],
    }


def test_an_employee_sees_their_own_profile_with_their_hints(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)
    token = people.login_for(employee_id, "employee")

    body = people.get(token, employee_id)

    assert set(body) == SELF
    assert body["view"] == "self"
    assert body["sensitive"] == {
        "pan_hint": "234F",
        "uan_hint": None,
        "esi_hint": None,
        "bank_account_hint": "7890",
        "recorded": ["pan", "bank_account"],
    }


def test_an_employee_sees_their_own_onboarding_profile(people: People) -> None:
    employee_id = people.employee()  # still onboarding
    token = people.login_for(employee_id, "employee")
    assert people.get(token, employee_id)["view"] == "self"


def test_an_org_admin_sees_the_profile_without_restricted_data(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    body = people.get(people.token("org_admin"), employee_id)

    assert set(body) == PROFILE
    assert body["view"] == "profile"


def test_a_manager_sees_profiles_in_their_reporting_tree_only(people: People) -> None:
    boss = people.employee()
    manager = people.employee(manager_id=boss)
    direct = people.employee(manager_id=manager)
    indirect = people.employee(manager_id=direct)
    peer = people.employee(manager_id=boss)
    for employee_id in (boss, peer, direct, indirect):
        people.set_status(employee_id, "active")
    token = people.login_for(manager, "manager")

    assert people.get(token, direct)["view"] == "profile"
    assert set(people.get(token, indirect)) == PROFILE
    assert set(people.get(token, peer)) == DIRECTORY
    assert people.get(token, boss)["view"] == "directory"


def test_a_reporting_cycle_does_not_stop_the_lookup(people: People) -> None:
    first, second = people.employee(), people.employee()
    with people.accounts.tenant(people.org_id) as connection:
        connection.execute(
            text("UPDATE employees SET manager_id = :b WHERE id = :a"), {"a": first, "b": second}
        )
        connection.execute(
            text("UPDATE employees SET manager_id = :a WHERE id = :b"), {"a": first, "b": second}
        )
    outsider = people.employee()
    token = people.login_for(outsider, "manager")

    assert people.get(token, first)["view"] == "directory"


@pytest.mark.parametrize("role", ["employee", "recruiter"])
def test_others_see_directory_fields_only(people: People, role: str) -> None:
    employee_id = people.employee(sensitive=SENSITIVE, phone="+919876543210")
    people.set_status(employee_id, "active")

    body = people.get(people.token(role), employee_id)

    assert set(body) == DIRECTORY
    assert body["view"] == "directory"


@pytest.mark.parametrize(
    ("status", "employee_sees"),
    [("onboarding", False), ("active", True), ("notice", True), ("exited", False)],
)
def test_the_employee_role_sees_active_and_notice_colleagues_only(
    people: People, status: str, employee_sees: bool
) -> None:
    employee_id = people.employee()
    people.set_status(employee_id, status)

    assert people.status_code(people.token("employee"), employee_id) == (
        200 if employee_sees else 404
    )
    assert people.status_code(people.token("recruiter"), employee_id) == 200


# --- Not found and sign-in ------------------------------------------------------------


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, people: People
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    assert people.status_code(people.hr_token, other_id) == 404
    assert people.status_code(people.hr_token, uuid.uuid4()) == 404


def test_a_profile_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.get(f"{EMPLOYEES}/{uuid.uuid4()}").status_code == 401
