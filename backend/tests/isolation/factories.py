"""Minimal valid rows for each tenant table, used by the isolation suite.

Each factory inserts one row (and anything it needs) for `org_id` through the
connection it is given, and returns the new row's key. Data is synthetic.
"""

import uuid
from collections.abc import Callable

from sqlalchemy import Connection, text


def make_user(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    user_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO users (organisation_id, email, status)
            VALUES (:org_id, :email, 'active') RETURNING id
        """),
        {"org_id": org_id, "email": f"user-{uuid.uuid4().hex[:12]}@example.test"},
    ).scalar_one()
    return user_id


def make_user_role(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    user_id = make_user(connection, org_id)
    connection.execute(
        text("""
            INSERT INTO user_roles (organisation_id, user_id, role)
            VALUES (:org_id, :user_id, 'employee')
        """),
        {"org_id": org_id, "user_id": user_id},
    )
    return user_id


def make_file(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    file_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO files (organisation_id, storage_key, original_name, content_type,
                               size_bytes, sha256, purpose)
            VALUES (:org_id, :key, 'logo.png', 'image/png', 1, :sha, 'logo')
            RETURNING id
        """),
        {"org_id": org_id, "key": f"org/{org_id}/logo/{uuid.uuid4()}", "sha": bytes(32)},
    ).scalar_one()
    return file_id


def make_organisation_settings(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    connection.execute(
        text("""
            INSERT INTO organisation_settings (organisation_id, lop_proration_method,
                                               ai_features, ai_monthly_token_budget,
                                               retention_days)
            VALUES (:org_id, 'calendar_days', '{}', 1000000, '{}')
        """),
        {"org_id": org_id},
    )
    return org_id


def make_audit_log(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    connection.execute(
        text("""
            INSERT INTO audit_logs (organisation_id, actor_roles, source, action,
                                    entity_type, outcome)
            VALUES (:org_id, '{}', 'system', 'test.isolation', 'test', 'success')
        """),
        {"org_id": org_id},
    )
    return org_id


def make_background_job(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    job_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO background_jobs (organisation_id, job_type, idempotency_key)
            VALUES (:org_id, 'test_job', :key) RETURNING id
        """),
        {"org_id": org_id, "key": f"test-{uuid.uuid4()}"},
    ).scalar_one()
    return job_id


def make_privacy_acknowledgement(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    user_id = make_user(connection, org_id)
    ack_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO privacy_acknowledgements (organisation_id, user_id, notice_version)
            VALUES (:org_id, :user_id, 'v1') RETURNING id
        """),
        {"org_id": org_id, "user_id": user_id},
    ).scalar_one()
    return ack_id


def make_email_outbox(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    outbox_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO email_outbox (organisation_id, to_email, template, template_params)
            VALUES (:org_id, :to_email, 'welcome', '{}') RETURNING id
        """),
        {"org_id": org_id, "to_email": f"user-{uuid.uuid4().hex[:12]}@example.test"},
    ).scalar_one()
    return outbox_id


def _named(connection: Connection, statement: str, org_id: uuid.UUID) -> uuid.UUID:
    row_id: uuid.UUID = connection.execute(
        text(statement), {"org_id": org_id, "name": f"Unit {uuid.uuid4().hex[:8]}"}
    ).scalar_one()
    return row_id


def make_department(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    return _named(
        connection,
        "INSERT INTO departments (organisation_id, name) VALUES (:org_id, :name) RETURNING id",
        org_id,
    )


def make_designation(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    return _named(
        connection,
        "INSERT INTO designations (organisation_id, title) VALUES (:org_id, :name) RETURNING id",
        org_id,
    )


def make_location(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    return _named(
        connection,
        "INSERT INTO locations (organisation_id, name, state_code) "
        "VALUES (:org_id, :name, 'GJ') RETURNING id",
        org_id,
    )


def make_employee(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    employee_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO employees (organisation_id, employee_code, first_name, work_email,
                                   department_id, designation_id, location_id,
                                   employment_type, date_of_joining)
            VALUES (:org_id, :code, 'Asha', :email, :department, :designation, :location,
                    'full_time', DATE '2026-01-05')
            RETURNING id
        """),
        {
            "org_id": org_id,
            "code": f"E-{uuid.uuid4().hex[:8]}",
            "email": f"employee-{uuid.uuid4().hex[:12]}@example.test",
            "department": make_department(connection, org_id),
            "designation": make_designation(connection, org_id),
            "location": make_location(connection, org_id),
        },
    ).scalar_one()
    return employee_id


def make_employee_sensitive(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    employee_id = make_employee(connection, org_id)
    connection.execute(
        text("""
            INSERT INTO employee_sensitive (employee_id, organisation_id, pan_enc, pan_hint)
            VALUES (:employee_id, :org_id, :ciphertext, '234F')
        """),
        {"employee_id": employee_id, "org_id": org_id, "ciphertext": bytes(40)},
    )
    return employee_id


def make_employee_job_history(connection: Connection, org_id: uuid.UUID) -> uuid.UUID:
    employee_id = make_employee(connection, org_id)
    history_id: uuid.UUID = connection.execute(
        text("""
            INSERT INTO employee_job_history (organisation_id, employee_id, effective_from,
                                              department_id, designation_id, location_id,
                                              employment_type, change_reason)
            SELECT organisation_id, id, date_of_joining, department_id, designation_id,
                   location_id, employment_type, 'joining'
            FROM employees WHERE id = :employee_id
            RETURNING id
        """),
        {"employee_id": employee_id},
    ).scalar_one()
    return history_id


FACTORIES: dict[str, Callable[[Connection, uuid.UUID], uuid.UUID]] = {
    "users": make_user,
    "user_roles": make_user_role,
    "files": make_file,
    "organisation_settings": make_organisation_settings,
    "audit_logs": make_audit_log,
    "background_jobs": make_background_job,
    "privacy_acknowledgements": make_privacy_acknowledgement,
    "email_outbox": make_email_outbox,
    "departments": make_department,
    "designations": make_designation,
    "locations": make_location,
    "employees": make_employee,
    "employee_sensitive": make_employee_sensitive,
    "employee_job_history": make_employee_job_history,
}
