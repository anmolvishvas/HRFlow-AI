"""SQL for `employees` and `employee_job_history`, run as `hrflow_app` in the tenant's
context (DATABASE §5.3). RLS limits every statement to the current organisation."""

import uuid
from collections.abc import Mapping
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

RETURNED = """
    id, employee_code, first_name, last_name, work_email::text AS work_email, phone,
    department_id, designation_id, location_id, manager_id, employment_type, status,
    date_of_joining, probation_end_date, exit_date, exit_reason, user_id, version,
    created_at, updated_at
"""

# The columns `insert_employee` takes from the caller.
INSERTED_COLUMNS = (
    "employee_code",
    "first_name",
    "last_name",
    "work_email",
    "phone",
    "department_id",
    "designation_id",
    "location_id",
    "manager_id",
    "employment_type",
    "date_of_joining",
    "probation_end_date",
)


async def manager_status(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> str | None:
    """The status of an employee of this organisation, or None if there is none."""
    status: str | None = (
        await session.execute(
            text("""
                SELECT status FROM employees
                WHERE organisation_id = :organisation_id AND id = :id
            """),
            {"organisation_id": organisation_id, "id": employee_id},
        )
    ).scalar_one_or_none()
    return status


async def insert_employee(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    values: Mapping[str, object],
    *,
    actor: uuid.UUID,
) -> dict[str, object] | None:
    """Insert an `onboarding` employee; None if the code or work email is taken."""
    columns = ", ".join(INSERTED_COLUMNS)
    placeholders = ", ".join(f":{column}" for column in INSERTED_COLUMNS)
    row = (
        (
            await session.execute(
                text(f"""
                    INSERT INTO employees (organisation_id, created_by, updated_by, {columns})
                    VALUES (:organisation_id, :actor, :actor, {placeholders})
                    ON CONFLICT DO NOTHING
                    RETURNING {RETURNED}
                """),  # noqa: S608 - fixed column lists
                {
                    **{column: values[column] for column in INSERTED_COLUMNS},
                    "organisation_id": organisation_id,
                    "actor": actor,
                },
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def taken_fields(
    session: AsyncSession, organisation_id: uuid.UUID, *, employee_code: str, work_email: str
) -> list[str]:
    """Which of the code and work email another employee already has."""
    row = (
        await session.execute(
            text("""
                SELECT bool_or(employee_code = :code) AS code,
                       bool_or(work_email = :email) AS email
                FROM employees
                WHERE organisation_id = :organisation_id
                  AND (employee_code = :code OR work_email = :email)
            """),
            {"organisation_id": organisation_id, "code": employee_code, "email": work_email},
        )
    ).one()
    return [
        name for name, taken in (("employee_code", row.code), ("work_email", row.email)) if taken
    ]


async def link_user(
    session: AsyncSession, employee_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, object]:
    """Set the login of an employee created in the same transaction."""
    row = (
        (
            await session.execute(
                text(f"""
                    UPDATE employees SET user_id = :user_id WHERE id = :id
                    RETURNING {RETURNED}
                """),  # noqa: S608 - fixed column list
                {"id": employee_id, "user_id": user_id},
            )
        )
        .mappings()
        .one()
    )
    return dict(row)


async def insert_job_history(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee: Mapping[str, object],
    *,
    effective_from: date,
    change_reason: str,
    actor: uuid.UUID,
) -> None:
    """Append a job history entry with the employee's current job fields (FR-EMP-04)."""
    await session.execute(
        text("""
            INSERT INTO employee_job_history (
                organisation_id, employee_id, effective_from, department_id, designation_id,
                location_id, manager_id, employment_type, change_reason, recorded_by
            ) VALUES (
                :organisation_id, :employee_id, :effective_from, :department_id,
                :designation_id, :location_id, :manager_id, :employment_type,
                :change_reason, :actor
            )
        """),
        {
            "organisation_id": organisation_id,
            "employee_id": employee["id"],
            "effective_from": effective_from,
            "department_id": employee["department_id"],
            "designation_id": employee["designation_id"],
            "location_id": employee["location_id"],
            "manager_id": employee["manager_id"],
            "employment_type": employee["employment_type"],
            "change_reason": change_reason,
            "actor": actor,
        },
    )
