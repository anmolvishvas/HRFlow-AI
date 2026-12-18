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


# The columns `update_employee` may set.
UPDATABLE_COLUMNS = frozenset(
    {
        "first_name",
        "last_name",
        "phone",
        "probation_end_date",
        "department_id",
        "designation_id",
        "location_id",
        "manager_id",
        "employment_type",
    }
)


async def update_employee(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    values: Mapping[str, object],
    *,
    version: int,
    actor: uuid.UUID,
) -> dict[str, object] | None:
    """Set the given columns, if any, and bump `version` if it is still `version`;
    None if not."""
    unknown = set(values) - UPDATABLE_COLUMNS
    if unknown:
        raise ValueError(f"Not updatable in employees: {sorted(unknown)}")
    assignments = "".join(f"{name} = :{name}, " for name in sorted(values))
    row = (
        (
            await session.execute(
                text(f"""
                    UPDATE employees
                    SET {assignments}version = version + 1, updated_by = :actor
                    WHERE organisation_id = :organisation_id AND id = :id
                      AND version = :version
                    RETURNING {RETURNED}
                """),  # noqa: S608 - column names checked against UPDATABLE_COLUMNS
                {
                    **values,
                    "organisation_id": organisation_id,
                    "id": employee_id,
                    "version": version,
                    "actor": actor,
                },
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def set_status(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    *,
    status: str,
    exit_date: date | None,
    exit_reason: str | None,
    version: int,
    actor: uuid.UUID,
) -> dict[str, object] | None:
    """Set the lifecycle status and exit fields if `version` is current; None if not."""
    row = (
        (
            await session.execute(
                text(f"""
                    UPDATE employees
                    SET status = :status, exit_date = :exit_date, exit_reason = :exit_reason,
                        version = version + 1, updated_by = :actor
                    WHERE organisation_id = :organisation_id AND id = :id
                      AND version = :version
                    RETURNING {RETURNED}
                """),  # noqa: S608 - fixed column list
                {
                    "status": status,
                    "exit_date": exit_date,
                    "exit_reason": exit_reason,
                    "organisation_id": organisation_id,
                    "id": employee_id,
                    "version": version,
                    "actor": actor,
                },
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def job_history(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    *,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    """An employee's job history, newest first, and the total number of entries."""
    params = {"organisation_id": organisation_id, "employee_id": employee_id}
    where = "organisation_id = :organisation_id AND employee_id = :employee_id"
    total: int = (
        await session.execute(
            text(f"SELECT count(*) FROM employee_job_history WHERE {where}"),  # noqa: S608
            params,
        )
    ).scalar_one()
    rows = (
        (
            await session.execute(
                text(f"""
                    SELECT id, effective_from, department_id, designation_id, location_id,
                           manager_id, employment_type, change_reason, recorded_by, created_at
                    FROM employee_job_history WHERE {where}
                    ORDER BY effective_from DESC, created_at DESC, id
                    LIMIT :limit OFFSET :offset
                """),  # noqa: S608 - fixed fragments
                {**params, "limit": limit, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows], total


# Active and notice employees: the whole organisation, or a root and everyone below it.
_CHART_ALL = (
    "SELECT id FROM employees WHERE organisation_id = :o AND status IN ('active', 'notice')"
)
_CHART_SUBTREE = """
    WITH RECURSIVE tree (id) AS (
        SELECT id FROM employees
        WHERE organisation_id = :o AND id = :root AND status IN ('active', 'notice')
        UNION
        SELECT e.id FROM employees e JOIN tree ON e.manager_id = tree.id
        WHERE e.organisation_id = :o AND e.status IN ('active', 'notice')
    )
    SELECT id FROM tree
"""


async def org_chart(
    session: AsyncSession, organisation_id: uuid.UUID, root_id: uuid.UUID | None, *, limit: int
) -> list[dict[str, object]]:
    """Active and notice employees, or those at and below `root_id`, sorted by name
    with the root first. The walk down follows `manager_id`; UNION stops on a cycle."""
    scope = _CHART_ALL if root_id is None else _CHART_SUBTREE
    rows = (
        (
            await session.execute(
                text(f"""
                    SELECT id, first_name, last_name, designation_id, manager_id
                    FROM employees
                    WHERE organisation_id = :o AND id IN ({scope})
                    ORDER BY (id = :root) IS TRUE DESC, lower(first_name),
                             lower(coalesce(last_name, '')), id
                    LIMIT :limit
                """),  # noqa: S608 - fixed fragments
                {"o": organisation_id, "root": root_id, "limit": limit},
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


async def latest_job_change(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> date | None:
    """The `effective_from` of the employee's latest job history entry."""
    latest: date | None = (
        await session.execute(
            text("""
                SELECT max(effective_from) FROM employee_job_history
                WHERE organisation_id = :organisation_id AND employee_id = :employee_id
            """),
            {"organisation_id": organisation_id, "employee_id": employee_id},
        )
    ).scalar_one()
    return latest


# API field name -> (encrypted column, hint column or None) in `employee_sensitive`.
SENSITIVE_COLUMNS: Mapping[str, tuple[str, str | None]] = {
    "date_of_birth": ("date_of_birth_enc", None),
    "gender": ("gender_enc", None),
    "personal_address": ("personal_address_enc", None),
    "emergency_contact": ("emergency_contact_enc", None),
    "pan": ("pan_enc", "pan_hint"),
    "uan": ("uan_enc", "uan_hint"),
    "esi_number": ("esi_number_enc", "esi_hint"),
    "bank_account": ("bank_account_enc", "bank_account_hint"),
    "bank_ifsc": ("bank_ifsc_enc", None),
}
_SENSITIVE_WRITABLE = frozenset(
    column for pair in SENSITIVE_COLUMNS.values() for column in pair if column is not None
)


async def joining_date(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> date | None:
    """An employee's joining date, or None if this organisation has no such employee."""
    joined: date | None = (
        await session.execute(
            text("""
                SELECT date_of_joining FROM employees
                WHERE organisation_id = :organisation_id AND id = :id
            """),
            {"organisation_id": organisation_id, "id": employee_id},
        )
    ).scalar_one_or_none()
    return joined


async def upsert_sensitive(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    columns: Mapping[str, object],
    *,
    actor: uuid.UUID,
) -> None:
    """Set the given encrypted and hint columns, creating the row if needed."""
    unknown = set(columns) - _SENSITIVE_WRITABLE
    if unknown or not columns:
        raise ValueError(f"Not writable in employee_sensitive: {sorted(unknown)}")
    names = sorted(columns)
    await session.execute(
        text(f"""
            INSERT INTO employee_sensitive (employee_id, organisation_id, updated_by,
                                            {", ".join(names)})
            VALUES (:employee_id, :organisation_id, :actor, {", ".join(f":{n}" for n in names)})
            ON CONFLICT (employee_id) DO UPDATE SET
                updated_by = EXCLUDED.updated_by,
                {", ".join(f"{n} = EXCLUDED.{n}" for n in names)}
        """),  # noqa: S608 - column names checked against SENSITIVE_COLUMNS
        {**columns, "employee_id": employee_id, "organisation_id": organisation_id, "actor": actor},
    )


async def sensitive_summary(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> dict[str, object] | None:
    """The hints, and for each field whether it has a value; None if there is no row."""
    recorded = ", ".join(
        f"{encrypted} IS NOT NULL AS {field}" for field, (encrypted, _) in SENSITIVE_COLUMNS.items()
    )
    row = (
        (
            await session.execute(
                text(f"""
                    SELECT pan_hint, uan_hint, esi_hint, bank_account_hint, {recorded}
                    FROM employee_sensitive
                    WHERE organisation_id = :organisation_id AND employee_id = :employee_id
                """),  # noqa: S608 - column names from SENSITIVE_COLUMNS
                {"organisation_id": organisation_id, "employee_id": employee_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def sensitive_value(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID, encrypted: str
) -> bytes | None:
    """One encrypted column of an employee's Restricted fields, or None if it is empty."""
    if encrypted not in _SENSITIVE_WRITABLE or not encrypted.endswith("_enc"):
        raise ValueError(f"Not an encrypted employee_sensitive column: {encrypted}")
    stored: bytes | None = (
        await session.execute(
            text(f"""
                SELECT {encrypted} FROM employee_sensitive
                WHERE organisation_id = :organisation_id AND employee_id = :employee_id
            """),  # noqa: S608 - column name checked against SENSITIVE_COLUMNS
            {"organisation_id": organisation_id, "employee_id": employee_id},
        )
    ).scalar_one_or_none()
    return stored


async def employee(
    session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> dict[str, object] | None:
    """Every column of an employee of this organisation, or None."""
    row = (
        (
            await session.execute(
                text(f"""
                    SELECT {RETURNED} FROM employees
                    WHERE organisation_id = :organisation_id AND id = :id
                """),  # noqa: S608 - fixed column list
                {"organisation_id": organisation_id, "id": employee_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def employee_id_for_user(
    session: AsyncSession, organisation_id: uuid.UUID, user_id: uuid.UUID
) -> uuid.UUID | None:
    """The employee record linked to a login, if any."""
    found: uuid.UUID | None = (
        await session.execute(
            text("""
                SELECT id FROM employees
                WHERE organisation_id = :organisation_id AND user_id = :user_id
            """),
            {"organisation_id": organisation_id, "user_id": user_id},
        )
    ).scalar_one_or_none()
    return found


async def reports_to(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    manager_id: uuid.UUID,
) -> bool:
    """Whether `manager_id` is above `employee_id` in the reporting line, directly or
    indirectly. Walks up from the employee; UNION stops on a cycle."""
    found: bool = (
        await session.execute(
            text("""
                WITH RECURSIVE line (id, manager_id) AS (
                    SELECT id, manager_id FROM employees
                    WHERE organisation_id = :organisation_id AND id = :employee_id
                    UNION
                    SELECT e.id, e.manager_id
                    FROM employees e JOIN line ON e.id = line.manager_id
                    WHERE e.organisation_id = :organisation_id
                )
                SELECT EXISTS (SELECT 1 FROM line WHERE manager_id = :manager_id)
            """),
            {
                "organisation_id": organisation_id,
                "employee_id": employee_id,
                "manager_id": manager_id,
            },
        )
    ).scalar_one()
    return found


DIRECTORY_COLUMNS = """
    id, employee_code, first_name, last_name, work_email::text AS work_email, department_id,
    designation_id, location_id, manager_id, employment_type, status,
    (SELECT concat_ws(' ', m.first_name, m.last_name) FROM employees m
     WHERE m.organisation_id = employees.organisation_id AND m.id = employees.manager_id)
        AS manager_name
"""
# API sort value -> ORDER BY fragment; `id` last keeps pages stable.
DIRECTORY_SORTS: Mapping[str, str] = {
    "name": "lower(first_name), lower(coalesce(last_name, '')), id",
    "-name": "lower(first_name) DESC, lower(coalesce(last_name, '')) DESC, id",
    "date_of_joining": "date_of_joining, id",
    "-date_of_joining": "date_of_joining DESC, id",
}
# Each filter: query value name -> condition on a bound array.
_DIRECTORY_FILTERS: Mapping[str, str] = {
    "department_ids": "department_id = ANY(:department_ids)",
    "designation_ids": "designation_id = ANY(:designation_ids)",
    "location_ids": "location_id = ANY(:location_ids)",
    "manager_ids": "manager_id = ANY(:manager_ids)",
    "statuses": "status = ANY(CAST(:statuses AS text[]))",
}
_SEARCH = """(
    (first_name || ' ' || coalesce(last_name, '')) ILIKE :pattern ESCAPE '\\'
    OR employee_code ILIKE :pattern ESCAPE '\\'
    OR work_email::text ILIKE :pattern ESCAPE '\\'
)"""


def _like_pattern(term: str) -> str:
    """`%term%`, with LIKE wildcards in the term matched literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_directory(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    *,
    search: str | None,
    filters: Mapping[str, list[object]],
    sort: str,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    """A page of directory rows and the total. Empty filter lists are ignored."""
    unknown = set(filters) - set(_DIRECTORY_FILTERS)
    if unknown:
        raise ValueError(f"Unknown directory filters: {sorted(unknown)}")
    conditions = ["organisation_id = :organisation_id"]
    params: dict[str, object] = {"organisation_id": organisation_id}
    for name, values in filters.items():
        if values:
            conditions.append(_DIRECTORY_FILTERS[name])
            params[name] = values
    if search is not None:
        conditions.append(_SEARCH)
        params["pattern"] = _like_pattern(search)
    where = " AND ".join(conditions)
    rows = (
        (
            await session.execute(
                # Only whitelisted fragments are formatted in; values are bound.
                text(f"""
                    SELECT {DIRECTORY_COLUMNS}, count(*) OVER () AS total
                    FROM employees WHERE {where}
                    ORDER BY {DIRECTORY_SORTS[sort]} LIMIT :limit OFFSET :offset
                """),  # noqa: S608 - fragments from the constants above
                {**params, "limit": limit, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    if rows:
        return [dict(row) for row in rows], int(str(rows[0]["total"]))
    total: int = (
        await session.execute(
            text(f"SELECT count(*) FROM employees WHERE {where}"),  # noqa: S608 - as above
            params,
        )
    ).scalar_one()
    return [], total
