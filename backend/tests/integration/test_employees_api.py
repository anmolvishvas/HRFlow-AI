"""Creating employees through the API, against real Postgres, Redis and Mailpit
(API §5.2, API-22; PRD FR-EMP-03, FR-EMP-12, H1)."""

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from app.core.config import Settings
from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_invites import accept, add_member, invite_token, user_row
from tests.integration.test_password_recovery import bearer, field_errors, messages, signed_in

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")

EMPLOYEES = "/api/v1/employees"


def structure(api: TestClient, token: str) -> dict[str, str]:
    """A new department, designation and location, as `create` body fields."""
    suffix = uuid.uuid4().hex[:6]
    rows = {
        "department_id": ("/api/v1/departments", {"name": f"Finance {suffix}"}),
        "designation_id": ("/api/v1/designations", {"title": f"Analyst {suffix}"}),
        "location_id": ("/api/v1/locations", {"name": f"Office {suffix}", "state_code": "GJ"}),
    }
    ids = {}
    for field, (path, body) in rows.items():
        response = api.post(path, json=body, headers=bearer(token))
        assert response.status_code == 201
        ids[field] = response.json()["id"]
    return ids


def new_body(places: dict[str, str], **overrides: object) -> dict[str, object]:
    suffix = uuid.uuid4().hex[:8]
    return {
        "employee_code": f"E-{suffix}",
        "first_name": "Asha",
        "last_name": "Patel",
        "work_email": f"asha-{suffix}@example.test",
        "employment_type": "full_time",
        "date_of_joining": "2026-01-05",
        **places,
        **overrides,
    }


def create(api: TestClient, token: str, body: dict[str, object]) -> Response:
    response: Response = api.post(EMPLOYEES, json=body, headers=bearer(token))
    return response


def count(accounts: Accounts, org_id: uuid.UUID, table: str) -> int:
    with accounts.tenant(org_id) as connection:
        total: int = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()  # noqa: S608
    return total


@pytest.fixture
def admin(api: TestClient, accounts: Accounts) -> tuple[Account, str]:
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    return account, access_token


@pytest.fixture
def hr(api: TestClient, accounts: Accounts, admin: tuple[Account, str]) -> tuple[Account, str]:
    member = add_member(accounts, admin[0].org_id, "hr_manager")
    access_token, _ = signed_in(api, member)
    return member, access_token


@pytest.fixture
def places(api: TestClient, hr: tuple[Account, str]) -> dict[str, str]:
    return structure(api, hr[1])


# --- Create ---------------------------------------------------------------------------


def test_hr_creates_an_onboarding_employee_with_history_and_audit(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    body = new_body(places, phone="+91 98765-43210", probation_end_date="2026-07-05")

    response = create(api, token, body)

    assert response.status_code == 201
    employee = response.json()
    assert response.headers["location"] == f"{EMPLOYEES}/{employee['id']}"
    expected = dict(body)
    expected["phone"] = "+919876543210"
    assert {key: employee[key] for key in expected} == expected
    assert (employee["status"], employee["version"], employee["user_id"]) == (
        "onboarding",
        1,
        None,
    )
    assert (employee["manager_id"], employee["exit_date"], employee["exit_reason"]) == (
        None,
        None,
        None,
    )

    with accounts.tenant(member.org_id) as connection:
        history = connection.execute(
            text("""
                SELECT effective_from::text, change_reason, department_id::text,
                       designation_id::text, location_id::text, employment_type, recorded_by
                FROM employee_job_history WHERE employee_id = :id
            """),
            {"id": employee["id"]},
        ).all()
        audit = connection.execute(
            text("""
                SELECT action, actor_user_id, changes FROM audit_logs
                WHERE entity_type = 'employee' AND entity_id = :id
            """),
            {"id": employee["id"]},
        ).all()
    assert [tuple(row) for row in history] == [
        (
            "2026-01-05",
            "joining",
            places["department_id"],
            places["designation_id"],
            places["location_id"],
            "full_time",
            member.user_id,
        )
    ]
    [(action, actor, changes)] = audit
    assert (action, actor) == ("employees.employee.create", member.user_id)
    assert changes["employee_code"] == {"old": None, "new": body["employee_code"]}
    assert changes["status"] == {"old": None, "new": "onboarding"}
    # Fields left unset are left out.
    assert "user_id" not in changes
    assert "manager_id" not in changes


def test_text_fields_are_tidied(
    api: TestClient, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    _, token = hr
    response = create(api, token, new_body(places, first_name="  Asha   Ben ", last_name="  "))
    assert field_errors(response) == [("last_name", "value_error")]

    response = create(api, token, new_body(places, first_name="  Asha   Ben ", last_name=None))
    assert response.status_code == 201
    assert (response.json()["first_name"], response.json()["last_name"]) == ("Asha Ben", None)


def test_a_current_employee_can_be_the_manager(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    manager_id = create(api, token, new_body(places)).json()["id"]

    response = create(api, token, new_body(places, manager_id=manager_id))

    assert response.status_code == 201
    assert response.json()["manager_id"] == manager_id
    with accounts.tenant(member.org_id) as connection:
        recorded = connection.execute(
            text("SELECT manager_id::text FROM employee_job_history WHERE employee_id = :id"),
            {"id": response.json()["id"]},
        ).scalar_one()
    assert recorded == manager_id


# --- Invite ---------------------------------------------------------------------------


def test_invite_creates_a_linked_employee_login(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    hr: tuple[Account, str],
    places: dict[str, str],
) -> None:
    member, token = hr
    body = new_body(places, invite=True)

    response = create(api, token, body)

    assert response.status_code == 201
    user_id = response.json()["user_id"]
    assert user_id is not None
    row = user_row(accounts, member.org_id, user_id)
    assert (row["status"], row["roles"], row["granted_by"]) == (
        "invited",
        ["employee"],
        [member.user_id],
    )
    with accounts.tenant(member.org_id) as connection:
        actions = connection.execute(
            text("SELECT action FROM audit_logs WHERE entity_id IN (:u, :e) ORDER BY id"),
            {"u": str(user_id), "e": response.json()["id"]},
        ).scalars()
        assert list(actions) == ["auth.user.invite", "employees.employee.create"]

    assert accept(api, invite_token(settings, str(body["work_email"]))).status_code == 204
    assert user_row(accounts, member.org_id, user_id)["status"] == "active"


def test_an_email_with_a_login_anywhere_cannot_be_invited_and_nothing_is_created(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    elsewhere = accounts.create()  # a user of another organisation

    response = create(api, token, new_body(places, work_email=elsewhere.email, invite=True))

    assert response.status_code == 409
    assert count(accounts, member.org_id, "employees") == 0
    assert count(accounts, member.org_id, "employee_job_history") == 0
    assert messages(elsewhere.email) == []


# --- Conflicts and references ---------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "repeat", "message"),
    [
        ("employee_code", str, "An employee with this code already exists."),
        ("work_email", str.upper, "An employee with this work email already exists."),
    ],
)
def test_a_code_or_work_email_is_used_once_in_the_organisation(
    api: TestClient,
    accounts: Accounts,
    hr: tuple[Account, str],
    places: dict[str, str],
    field: str,
    repeat: Callable[[str], str],
    message: str,
) -> None:
    member, token = hr
    first = new_body(places)
    assert create(api, token, first).status_code == 201

    response = create(api, token, new_body(places, **{field: repeat(str(first[field]))}))

    assert response.status_code == 409
    assert response.json()["detail"] == message
    assert count(accounts, member.org_id, "employees") == 1


def test_codes_and_emails_are_per_organisation(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    _, token = hr
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    body = new_body(places)
    assert create(api, token, body).status_code == 201

    other_body = {**body, **structure(api, other_token)}
    assert create(api, other_token, other_body).status_code == 201


def test_unusable_references_are_field_errors(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    deleted = api.delete(f"/api/v1/designations/{places['designation_id']}", headers=bearer(token))
    assert deleted.status_code == 204
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_places = structure(api, other_token)
    other_employee = create(api, other_token, new_body(other_places)).json()["id"]

    response = create(
        api,
        token,
        new_body(
            places,
            department_id=str(uuid.uuid4()),  # unknown
            location_id=other_places["location_id"],  # another organisation's
            manager_id=other_employee,  # another organisation's
        ),
    )

    assert field_errors(response) == [
        ("department_id", "not_found"),
        ("designation_id", "not_found"),  # deleted
        ("location_id", "not_found"),
        ("manager_id", "not_found"),
    ]
    assert count(accounts, member.org_id, "employees") == 0


def test_an_exited_employee_cannot_be_the_manager(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    manager_id = create(api, token, new_body(places)).json()["id"]
    with accounts.tenant(member.org_id) as connection:
        connection.execute(
            text("UPDATE employees SET status = 'exited', exit_date = DATE '2026-02-01'"),
        )

    response = create(api, token, new_body(places, manager_id=manager_id))

    assert field_errors(response) == [("manager_id", "not_found")]


def test_probation_cannot_end_before_joining(
    api: TestClient, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    _, token = hr
    response = create(api, token, new_body(places, probation_end_date="2026-01-04"))
    assert field_errors(response) == [("probation_end_date", "before_joining")]


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"employee_code": "c" * 31}, [("employee_code", "too_long")]),
        ({"first_name": "a" * 101}, [("first_name", "too_long")]),
        ({"work_email": "not-an-email"}, [("work_email", "string_pattern_mismatch")]),
        ({"phone": "9876543210"}, [("phone", "string_pattern_mismatch")]),
        ({"employment_type": "freelance"}, [("employment_type", "enum")]),
        ({"date_of_joining": "05/01/2026"}, [("date_of_joining", "date_from_datetime_parsing")]),
        ({"organisation_id": str(uuid.uuid4())}, [("organisation_id", "extra_forbidden")]),
        ({"status": "active"}, [("status", "extra_forbidden")]),
        ({"department_id": None}, [("department_id", "uuid_type")]),
    ],
)
def test_create_validates_the_body(
    api: TestClient,
    hr: tuple[Account, str],
    places: dict[str, str],
    overrides: dict[str, object],
    expected: list[tuple[str, str]],
) -> None:
    _, token = hr
    assert field_errors(create(api, token, new_body(places, **overrides))) == expected


# --- Access ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager", "employee"])
def test_only_hr_creates_employees(
    api: TestClient,
    accounts: Accounts,
    hr: tuple[Account, str],
    places: dict[str, str],
    role: str,
) -> None:
    member, _ = hr
    token, _ = signed_in(api, add_member(accounts, member.org_id, role))

    assert create(api, token, new_body(places)).status_code == 403
    assert count(accounts, member.org_id, "employees") == 0


def test_create_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.post(EMPLOYEES, json={}).status_code == 401
