"""Employees, employee_sensitive and employee_job_history: constraints added by
migrations 0011 and 0012 (DATABASE §5.3, DB-18, DB-19; PRD FR-EMP-03..05). Cross-tenant checks
are in tests/isolation."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.isolation.factories import make_employee, make_user

pytestmark = pytest.mark.usefixtures("clean_database")


@pytest.fixture
def org_id(platform_engine: Engine) -> uuid.UUID:
    with platform_engine.begin() as connection:
        created: uuid.UUID = connection.execute(
            text("INSERT INTO organisations (name, slug) VALUES ('Employee Org', :s) RETURNING id"),
            {"s": f"employees-{uuid.uuid4().hex[:8]}"},
        ).scalar_one()
    return created


@contextmanager
def tenant(app_engine: Engine, org_id: uuid.UUID) -> Iterator[Connection]:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        yield connection


@pytest.fixture
def employee_id(app_engine: Engine, org_id: uuid.UUID) -> uuid.UUID:
    with tenant(app_engine, org_id) as connection:
        return make_employee(connection, org_id)


def copy_employee(connection: Connection, employee_id: uuid.UUID, **changes: str) -> None:
    """Insert a second employee like `employee_id`, with a fresh code and email unless given."""
    values = {
        "employee_code": f"'E-{uuid.uuid4().hex[:8]}'",
        "work_email": f"'copy-{uuid.uuid4().hex[:8]}@example.test'",
        **changes,
    }
    connection.execute(
        text(f"""
            INSERT INTO employees (organisation_id, employee_code, first_name, work_email,
                                   department_id, designation_id, location_id,
                                   employment_type, date_of_joining)
            SELECT organisation_id, {values["employee_code"]}, first_name,
                   {values["work_email"]}, department_id, designation_id, location_id,
                   employment_type, date_of_joining
            FROM employees WHERE id = :id
        """),  # noqa: S608 - values are fixed literals from the tests
        {"id": employee_id},
    )


def test_a_new_employee_starts_in_onboarding_at_version_1(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with tenant(app_engine, org_id) as connection:
        row = connection.execute(
            text("SELECT status, version FROM employees WHERE id = :id"), {"id": employee_id}
        ).one()
    assert (row.status, row.version) == ("onboarding", 1)


@pytest.mark.parametrize(
    ("assignment", "constraint"),
    [
        ("employee_code = ''", "ck_employees_employee_code"),
        ("first_name = ''", "ck_employees_first_name"),
        ("last_name = repeat('a', 101)", "ck_employees_last_name"),
        ("phone = '9876543210'", "ck_employees_phone"),
        ("phone = '+0123456789'", "ck_employees_phone"),
        ("manager_id = id", "ck_employees_manager_not_self"),
        ("employment_type = 'freelance'", "ck_employees_employment_type"),
        ("status = 'retired'", "ck_employees_status"),
        ("status = 'exited'", "ck_employees_exit_date"),
        ("probation_end_date = DATE '2026-01-04'", "ck_employees_probation_end_date"),
        ("exit_date = DATE '2025-12-31'", "ck_employees_exit_after_joining"),
        ("version = 0", "ck_employees_version"),
    ],
)
def test_invalid_employee_values_are_rejected(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID, assignment: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint), tenant(app_engine, org_id) as connection:
        connection.execute(
            text(f"UPDATE employees SET {assignment} WHERE id = :id"),  # noqa: S608 - fixed values
            {"id": employee_id},
        )


def test_valid_lifecycle_values_are_accepted(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    # An employee on notice may already have a planned exit date; an exited one must.
    with tenant(app_engine, org_id) as connection:
        connection.execute(
            text("""
                UPDATE employees SET phone = '+919876543210', status = 'notice',
                       probation_end_date = DATE '2026-07-05', exit_date = DATE '2026-12-31'
                WHERE id = :id
            """),
            {"id": employee_id},
        )
        connection.execute(
            text("UPDATE employees SET status = 'exited' WHERE id = :id"), {"id": employee_id}
        )


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"employee_code": "(SELECT employee_code FROM employees LIMIT 1)"}, "employee_code"),
        ({"work_email": "upper((SELECT work_email FROM employees LIMIT 1))"}, "work_email"),
    ],
)
def test_employee_code_and_work_email_are_unique_in_the_organisation(
    app_engine: Engine,
    org_id: uuid.UUID,
    employee_id: uuid.UUID,
    changes: dict[str, str],
    constraint: str,
) -> None:
    with (
        pytest.raises(IntegrityError, match=f"uq_employees_organisation_id_{constraint}"),
        tenant(app_engine, org_id) as connection,
    ):
        copy_employee(connection, employee_id, **changes)


def test_a_user_account_belongs_to_at_most_one_employee(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with tenant(app_engine, org_id) as connection:
        user_id = make_user(connection, org_id)
        connection.execute(
            text("UPDATE employees SET user_id = :user WHERE id = :id"),
            {"user": user_id, "id": employee_id},
        )
        copy_employee(connection, employee_id)
    with (
        pytest.raises(IntegrityError, match="uq_employees_user_id"),
        tenant(app_engine, org_id) as connection,
    ):
        connection.execute(
            text("UPDATE employees SET user_id = :user WHERE id <> :id"),
            {"user": user_id, "id": employee_id},
        )


def test_hints_hold_at_most_four_characters(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_employee_sensitive_pan_hint"),
        tenant(app_engine, org_id) as connection,
    ):
        connection.execute(
            text("""
                INSERT INTO employee_sensitive (employee_id, organisation_id, pan_hint)
                VALUES (:id, :org, '1234F')
            """),
            {"id": employee_id, "org": org_id},
        )


def test_sensitive_row_is_removed_with_its_employee(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with tenant(app_engine, org_id) as connection:
        connection.execute(
            text("INSERT INTO employee_sensitive (employee_id, organisation_id) VALUES (:id, :o)"),
            {"id": employee_id, "o": org_id},
        )
        connection.execute(text("DELETE FROM employees WHERE id = :id"), {"id": employee_id})
        remaining = connection.execute(text("SELECT count(*) FROM employee_sensitive")).scalar()
    assert remaining == 0


HISTORY_INSERT = """
    INSERT INTO employee_job_history (organisation_id, employee_id, effective_from, department_id,
                                      designation_id, location_id, employment_type, change_reason)
    SELECT organisation_id, id, :effective_from, department_id, designation_id, location_id,
           employment_type, :reason
    FROM employees WHERE id = :id
"""


def test_job_history_keeps_several_entries_for_one_date_latest_last(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    # DB-19: a same-day mistake is put right by a later `correction` entry.
    params = {"id": employee_id, "effective_from": "2026-01-05", "reason": "joining"}
    with tenant(app_engine, org_id) as connection:
        connection.execute(text(HISTORY_INSERT), params)
    with tenant(app_engine, org_id) as connection:
        connection.execute(text(HISTORY_INSERT), {**params, "reason": "correction"})

    with tenant(app_engine, org_id) as connection:
        reasons = connection.execute(
            text("""
                SELECT change_reason FROM employee_job_history
                WHERE employee_id = :id ORDER BY effective_from, created_at
            """),
            {"id": employee_id},
        ).scalars()
        assert list(reasons) == ["joining", "correction"]


def test_job_history_rejects_an_unknown_change_reason(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_employee_job_history_change_reason"),
        tenant(app_engine, org_id) as connection,
    ):
        connection.execute(
            text(HISTORY_INSERT),
            {"id": employee_id, "effective_from": "2026-02-01", "reason": "demotion"},
        )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE employee_job_history SET change_reason = 'correction'",
        "DELETE FROM employee_job_history",
    ],
)
def test_job_history_is_append_only_for_the_app_role(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID, statement: str
) -> None:
    with tenant(app_engine, org_id) as connection:
        connection.execute(
            text(HISTORY_INSERT),
            {"id": employee_id, "effective_from": "2026-01-05", "reason": "joining"},
        )
    with (
        pytest.raises(DBAPIError, match="permission denied"),
        tenant(app_engine, org_id) as connection,
    ):
        connection.execute(text(statement))


def test_a_department_head_must_be_an_employee(
    app_engine: Engine, org_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    with tenant(app_engine, org_id) as connection:
        connection.execute(
            text("""
                UPDATE departments SET head_employee_id = :id
                WHERE id = (SELECT department_id FROM employees WHERE id = :id)
            """),
            {"id": employee_id},
        )
    with (
        pytest.raises(IntegrityError, match="fk_departments_head_employee"),
        tenant(app_engine, org_id) as connection,
    ):
        connection.execute(
            text("UPDATE departments SET head_employee_id = :missing"), {"missing": uuid.uuid4()}
        )
