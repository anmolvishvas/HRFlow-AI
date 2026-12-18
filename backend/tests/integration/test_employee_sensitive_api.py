"""Restricted employee fields through the API, against real Postgres and Redis
(API §5.2, API-23; PRD FR-EMP-03, FR-EMP-06, FR-EMP-12; NFR-SEC-05)."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from app.core.config import Settings
from app.core.security import FieldCipher, FieldContext, FieldDecryptionError
from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employees_api import admin, create, hr, new_body, places, structure
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, field_errors, signed_in

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")

SENSITIVE = {
    "date_of_birth": "1990-04-12",
    "gender": "female",
    "personal_address": "  12 Example Road\nAhmedabad 380001  ",
    "emergency_contact": {"name": "Ravi  Patel", "relation": "Brother", "phone": "+91 98250 12345"},
    "pan": "abcde 1234 f",
    "uan": "100200300400",
    "esi_number": "3100123456",
    "bank_account": "001234567890",
    "bank_ifsc": "hdfc0001234",
}
# What is encrypted for each field after tidying.
PLAINTEXT = {
    "date_of_birth": "1990-04-12",
    "gender": "female",
    "personal_address": "12 Example Road\nAhmedabad 380001",
    "emergency_contact": json.dumps(
        {"name": "Ravi Patel", "relation": "Brother", "phone": "+919825012345"},
        separators=(",", ":"),
    ),
    "pan": "ABCDE1234F",
    "uan": "100200300400",
    "esi_number": "3100123456",
    "bank_account": "001234567890",
    "bank_ifsc": "HDFC0001234",
}
COLUMNS = {field: f"{field}_enc" for field in PLAINTEXT}
ALL_FIELDS = list(PLAINTEXT)


def patch(api: TestClient, token: str, employee_id: object, body: object) -> Response:
    response: Response = api.patch(
        f"/api/v1/employees/{employee_id}/sensitive", json=body, headers=bearer(token)
    )
    return response


def stored(accounts: Accounts, org_id: uuid.UUID, employee_id: object) -> dict[str, object]:
    with accounts.tenant(org_id) as connection:
        row = connection.execute(
            text("SELECT * FROM employee_sensitive WHERE employee_id = :id"), {"id": employee_id}
        ).mappings()
        return dict(row.one())


def decrypted(
    settings: Settings, row: dict[str, object], org_id: uuid.UUID, employee_id: object
) -> dict[str, str | None]:
    cipher = FieldCipher.from_settings(settings)
    values: dict[str, str | None] = {}
    for field, column in COLUMNS.items():
        value = row[column]
        assert value is None or isinstance(value, bytes)
        context = FieldContext("employee_sensitive", column, uuid.UUID(str(employee_id)), org_id)
        values[field] = None if value is None else cipher.decrypt(value, context)
    return values


def audit_changes(accounts: Accounts, org_id: uuid.UUID, action: str) -> list[dict[str, object]]:
    with accounts.tenant(org_id) as connection:
        rows = connection.execute(
            text("SELECT changes FROM audit_logs WHERE action = :a ORDER BY id"), {"a": action}
        ).scalars()
        return list(rows)


def hints(response: Response) -> dict[str, object]:
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


# --- On create ------------------------------------------------------------------------


def test_create_encrypts_restricted_fields_and_keeps_hints(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    hr: tuple[Account, str],
    places: dict[str, str],
) -> None:
    member, token = hr

    response = create(api, token, new_body(places, sensitive=SENSITIVE))

    assert response.status_code == 201
    employee_id = response.json()["id"]
    assert "sensitive" not in response.json()
    row = stored(accounts, member.org_id, employee_id)
    assert decrypted(settings, row, member.org_id, employee_id) == PLAINTEXT
    for field, plaintext in PLAINTEXT.items():
        ciphertext = row[COLUMNS[field]]
        assert isinstance(ciphertext, bytes)
        assert plaintext.encode() not in ciphertext
    assert (row["pan_hint"], row["uan_hint"], row["esi_hint"], row["bank_account_hint"]) == (
        "234F",
        "0400",
        "3456",
        "7890",
    )
    assert row["updated_by"] == member.user_id

    [changes] = audit_changes(accounts, member.org_id, "employees.employee.create")
    assert {field: changes[field] for field in PLAINTEXT} == dict.fromkeys(PLAINTEXT, "changed")
    serialised = json.dumps(changes)
    for plaintext in ("ABCDE1234F", "100200300400", "001234567890", "1990-04-12"):
        assert plaintext not in serialised


def test_create_without_restricted_values_stores_no_row(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    member, token = hr
    response = create(api, token, new_body(places, sensitive={"pan": None}))
    assert response.status_code == 201
    with accounts.tenant(member.org_id) as connection:
        assert connection.execute(text("SELECT count(*) FROM employee_sensitive")).scalar() == 0


def test_create_rejects_a_birth_date_on_or_after_joining(
    api: TestClient, hr: tuple[Account, str], places: dict[str, str]
) -> None:
    _, token = hr
    body = new_body(places, sensitive={"date_of_birth": "2026-01-05"})
    assert field_errors(create(api, token, body)) == [("sensitive.date_of_birth", "after_joining")]


# --- PATCH /employees/{id}/sensitive --------------------------------------------------


@pytest.fixture
def employee_id(api: TestClient, hr: tuple[Account, str], places: dict[str, str]) -> str:
    response = create(api, hr[1], new_body(places))
    assert response.status_code == 201
    created: str = response.json()["id"]
    return created


def test_hr_sets_changes_and_clears_restricted_fields(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    hr: tuple[Account, str],
    employee_id: str,
) -> None:
    member, token = hr

    assert hints(patch(api, token, employee_id, SENSITIVE)) == {
        "pan_hint": "234F",
        "uan_hint": "0400",
        "esi_hint": "3456",
        "bank_account_hint": "7890",
        "recorded": ALL_FIELDS,
    }

    # Fields left out keep their value; null clears a field and its hint.
    summary = hints(patch(api, token, employee_id, {"pan": "PQRST6789Z", "bank_account": None}))
    assert (summary["pan_hint"], summary["bank_account_hint"]) == ("789Z", None)
    assert summary["recorded"] == [field for field in ALL_FIELDS if field != "bank_account"]
    values = decrypted(settings, stored(accounts, member.org_id, employee_id), member.org_id,
                       employee_id)  # fmt: skip
    assert values == {**PLAINTEXT, "pan": "PQRST6789Z", "bank_account": None}

    assert audit_changes(accounts, member.org_id, "employees.sensitive.update") == [
        dict.fromkeys(ALL_FIELDS, "changed"),
        {"bank_account": "changed", "pan": "changed"},
    ]


def test_an_empty_body_changes_nothing(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], employee_id: str
) -> None:
    member, token = hr
    assert hints(patch(api, token, employee_id, {})) == {
        "pan_hint": None,
        "uan_hint": None,
        "esi_hint": None,
        "bank_account_hint": None,
        "recorded": [],
    }
    assert audit_changes(accounts, member.org_id, "employees.sensitive.update") == []


def test_values_are_bound_to_their_employee(
    api: TestClient,
    settings: Settings,
    accounts: Accounts,
    hr: tuple[Account, str],
    places: dict[str, str],
    employee_id: str,
) -> None:
    member, token = hr
    other_id = create(api, token, new_body(places)).json()["id"]
    assert patch(api, token, employee_id, {"pan": "ABCDE1234F"}).status_code == 200
    ciphertext = stored(accounts, member.org_id, employee_id)["pan_enc"]
    assert isinstance(ciphertext, bytes)

    cipher = FieldCipher.from_settings(settings)
    with pytest.raises(FieldDecryptionError, match="does not belong to this field"):
        cipher.decrypt(
            ciphertext,
            FieldContext("employee_sensitive", "pan_enc", uuid.UUID(other_id), member.org_id),
        )


def test_a_birth_date_on_or_after_joining_is_refused(
    api: TestClient, hr: tuple[Account, str], employee_id: str
) -> None:
    _, token = hr
    response = patch(api, token, employee_id, {"date_of_birth": "2026-02-01"})
    assert field_errors(response) == [("date_of_birth", "after_joining")]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"pan": "ABCD1234F"}, [("pan", "string_pattern_mismatch")]),
        ({"uan": "10020030040"}, [("uan", "string_pattern_mismatch")]),
        ({"esi_number": "31001234567"}, [("esi_number", "string_pattern_mismatch")]),
        ({"bank_account": "12345678"}, [("bank_account", "string_pattern_mismatch")]),
        ({"bank_ifsc": "HDFC1001234"}, [("bank_ifsc", "string_pattern_mismatch")]),
        ({"date_of_birth": "1899-12-31"}, [("date_of_birth", "value_error")]),
        ({"gender": "unknown"}, [("gender", "enum")]),
        ({"personal_address": "   "}, [("personal_address", "value_error")]),
        ({"personal_address": "a" * 501}, [("personal_address", "too_long")]),
        (
            {"emergency_contact": {"name": "Ravi", "relation": "Brother"}},
            [("emergency_contact.phone", "missing")],
        ),
        ({"salary": "1"}, [("salary", "extra_forbidden")]),
    ],
)
def test_update_validates_the_body(
    api: TestClient,
    hr: tuple[Account, str],
    employee_id: str,
    body: dict[str, object],
    expected: list[tuple[str, str]],
) -> None:
    _, token = hr
    assert field_errors(patch(api, token, employee_id, body)) == expected


# --- Access ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["org_admin", "recruiter", "manager", "employee"])
def test_only_hr_sets_restricted_fields(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], employee_id: str, role: str
) -> None:
    member, _ = hr
    token, _ = signed_in(api, add_member(accounts, member.org_id, role))
    assert patch(api, token, employee_id, {"pan": "ABCDE1234F"}).status_code == 403


def test_another_organisations_or_an_unknown_employee_is_not_found(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str]
) -> None:
    _, token = hr
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    assert patch(api, token, other_id, {"pan": "ABCDE1234F"}).status_code == 404
    assert patch(api, token, uuid.uuid4(), {"pan": "ABCDE1234F"}).status_code == 404
    with accounts.tenant(other_hr.org_id) as connection:
        assert connection.execute(text("SELECT count(*) FROM employee_sensitive")).scalar() == 0


def test_update_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.patch(f"/api/v1/employees/{uuid.uuid4()}/sensitive", json={}).status_code == 401
