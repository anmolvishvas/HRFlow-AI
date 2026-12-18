"""Revealing one Restricted employee field through the API, against real Postgres and
Redis (API §5.2, §8, API-26; PRD FR-EMP-06, NFR-SEC-05; DESIGN §8.2)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from app.core import ratelimit
from tests.integration.test_auth_sessions import Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import People, people
from tests.integration.test_employee_sensitive_api import SENSITIVE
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

# What each field reveals after tidying on the way in.
REVEALED = {
    "date_of_birth": "1990-04-12",
    "gender": "female",
    "personal_address": "12 Example Road\nAhmedabad 380001",
    "emergency_contact": {"name": "Ravi Patel", "relation": "Brother", "phone": "+919825012345"},
    "pan": "ABCDE1234F",
    "uan": "100200300400",
    "esi_number": "3100123456",
    "bank_account": "001234567890",
    "bank_ifsc": "HDFC0001234",
}


def reveal(api: TestClient, token: str | None, employee_id: object, field: str) -> Response:
    headers = bearer(token) if token is not None else {}
    response: Response = api.post(
        f"{EMPLOYEES}/{employee_id}/sensitive/{field}/reveal", headers=headers
    )
    return response


def reveal_audits(accounts: Accounts, org_id: uuid.UUID) -> list[dict[str, object]]:
    with accounts.tenant(org_id) as connection:
        rows = connection.execute(
            text("""
                SELECT entity_id::text AS entity_id, changes FROM audit_logs
                WHERE action = 'employees.sensitive.reveal' ORDER BY id
            """)
        ).mappings()
        return [dict(row) for row in rows]


# --- Who may reveal -------------------------------------------------------------------


@pytest.mark.parametrize("field", list(REVEALED))
def test_hr_reveals_each_field_in_plain_text_without_caching(people: People, field: str) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    response = reveal(people.api, people.hr_token, employee_id, field)

    assert response.status_code == 200, response.text
    assert response.json() == {"field": field, "value": REVEALED[field]}
    assert response.headers["Cache-Control"] == "no-store"


def test_an_employee_reveals_their_own_field(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)
    token = people.login_for(employee_id, "employee")

    response = reveal(people.api, token, employee_id, "bank_account")

    assert response.status_code == 200
    assert response.json() == {"field": "bank_account", "value": "001234567890"}


def test_an_employee_cannot_reveal_a_colleagues_field(people: People) -> None:
    own_id = people.employee(work_email="own@example.test", employee_code="E-OWN")
    colleague_id = people.employee(
        work_email="colleague@example.test", employee_code="E-COL", sensitive=SENSITIVE
    )
    token = people.login_for(own_id, "employee")

    assert reveal(people.api, token, colleague_id, "pan").status_code == 403


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager"])
def test_other_roles_cannot_reveal(people: People, role: str) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    assert reveal(people.api, people.token(role), employee_id, "pan").status_code == 403


def test_a_manager_cannot_reveal_their_own_field(people: People) -> None:
    # D-11: only HR and the Employee role carry the reveal permission.
    employee_id = people.employee(sensitive=SENSITIVE)
    token = people.login_for(employee_id, "manager")

    assert reveal(people.api, token, employee_id, "pan").status_code == 403


# --- Audit ----------------------------------------------------------------------------


def test_each_reveal_is_audited_with_the_field_name_only(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    reveal(people.api, people.hr_token, employee_id, "pan")
    reveal(people.api, people.hr_token, employee_id, "emergency_contact")

    audits = reveal_audits(people.accounts, people.org_id)
    assert audits == [
        {"entity_id": employee_id, "changes": {"field": "pan"}},
        {"entity_id": employee_id, "changes": {"field": "emergency_contact"}},
    ]
    assert "ABCDE1234F" not in str(audits)


def test_a_refused_reveal_is_not_audited(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    reveal(people.api, people.token("org_admin"), employee_id, "pan")

    assert reveal_audits(people.accounts, people.org_id) == []


# --- Not found, validation and sign-in ------------------------------------------------


def test_an_empty_field_is_not_found_and_not_audited(people: People) -> None:
    employee_id = people.employee(sensitive={"pan": "ABCDE1234F"})
    no_row_id = people.employee(work_email="norow@example.test", employee_code="E-NOROW")

    assert reveal(people.api, people.hr_token, employee_id, "uan").status_code == 404
    assert reveal(people.api, people.hr_token, no_row_id, "pan").status_code == 404
    assert reveal_audits(people.accounts, people.org_id) == []


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, people: People
) -> None:
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    body = new_body(structure(api, other_token), sensitive=SENSITIVE)
    other_id = create(api, other_token, body).json()["id"]

    assert reveal(api, people.hr_token, other_id, "pan").status_code == 404
    assert reveal(api, people.hr_token, uuid.uuid4(), "pan").status_code == 404


def test_an_unknown_field_is_rejected(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)

    assert reveal(people.api, people.hr_token, employee_id, "salary").status_code == 422


def test_a_reveal_needs_a_signed_in_user(api: TestClient) -> None:
    assert reveal(api, None, uuid.uuid4(), "pan").status_code == 401


# --- Rate limit -----------------------------------------------------------------------


def test_reveals_past_the_hourly_limit_are_refused(people: People) -> None:
    employee_id = people.employee(sensitive=SENSITIVE)
    for _ in range(ratelimit.REVEAL_PER_USER.limit):
        assert reveal(people.api, people.hr_token, employee_id, "pan").status_code == 200

    response = reveal(people.api, people.hr_token, employee_id, "pan")

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert len(reveal_audits(people.accounts, people.org_id)) == ratelimit.REVEAL_PER_USER.limit
