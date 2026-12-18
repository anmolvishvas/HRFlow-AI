"""SQL for `organisation_settings`, run as `hrflow_app` in the tenant's context
(DATABASE §5.1). RLS limits every statement to the current organisation."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

# Columns PATCH may change. The SET clause is built only from these names.
UPDATABLE_COLUMNS = frozenset(
    {
        "timezone",
        "financial_year_start_month",
        "leave_year_start_month",
        "working_days",
        "full_day_min_minutes",
        "half_day_min_minutes",
        "lop_proration_method",
        "retention_days",
    }
)
_COLUMNS = (
    "timezone, currency, financial_year_start_month, leave_year_start_month, working_days, "
    "full_day_min_minutes, half_day_min_minutes, lop_proration_method, retention_days, "
    "updated_at"
)


@dataclass(frozen=True, slots=True)
class SettingsRow:
    timezone: str
    currency: str
    financial_year_start_month: int
    leave_year_start_month: int
    working_days: list[int]
    full_day_min_minutes: int
    half_day_min_minutes: int
    lop_proration_method: str
    retention_days: dict[str, int]
    updated_at: datetime


async def insert_defaults(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    *,
    lop_proration_method: str,
    ai_monthly_token_budget: int,
    retention_days: Mapping[str, int],
) -> bool:
    """Insert the settings row; the other columns take their DATABASE §5.1 defaults.
    False if the organisation already has one."""
    result = await session.execute(
        text("""
            INSERT INTO organisation_settings (organisation_id, lop_proration_method,
                                               ai_features, ai_monthly_token_budget,
                                               retention_days)
            VALUES (:organisation_id, :lop, '{}', :budget, :retention)
            ON CONFLICT (organisation_id) DO NOTHING
            RETURNING organisation_id
        """).bindparams(bindparam("retention", type_=JSONB)),
        {
            "organisation_id": organisation_id,
            "lop": lop_proration_method,
            "budget": ai_monthly_token_budget,
            "retention": dict(retention_days),
        },
    )
    return result.scalar_one_or_none() is not None


async def delete_settings(session: AsyncSession, organisation_id: uuid.UUID) -> None:
    await session.execute(
        text("DELETE FROM organisation_settings WHERE organisation_id = :organisation_id"),
        {"organisation_id": organisation_id},
    )


async def settings(session: AsyncSession, *, for_update: bool = False) -> SettingsRow | None:
    lock = " FOR UPDATE" if for_update else ""
    query = text(f"SELECT {_COLUMNS} FROM organisation_settings{lock}")  # noqa: S608 - constants only
    row = (await session.execute(query)).mappings().one_or_none()
    if row is None:
        return None
    return SettingsRow(
        timezone=row["timezone"],
        currency=row["currency"],
        financial_year_start_month=row["financial_year_start_month"],
        leave_year_start_month=row["leave_year_start_month"],
        working_days=list(row["working_days"]),
        full_day_min_minutes=row["full_day_min_minutes"],
        half_day_min_minutes=row["half_day_min_minutes"],
        lop_proration_method=row["lop_proration_method"],
        retention_days=dict(row["retention_days"]),
        updated_at=row["updated_at"],
    )


async def update_settings(
    session: AsyncSession, changes: Mapping[str, object], *, updated_by: uuid.UUID
) -> None:
    unknown = set(changes) - UPDATABLE_COLUMNS
    if unknown:
        raise ValueError(f"Not updatable: {sorted(unknown)}")
    assignments = ", ".join(f"{column} = :{column}" for column in sorted(changes))
    statement = text(
        f"UPDATE organisation_settings SET {assignments}, updated_by = :updated_by"  # noqa: S608 - names checked against UPDATABLE_COLUMNS
    )
    if "retention_days" in changes:
        statement = statement.bindparams(bindparam("retention_days", type_=JSONB))
    await session.execute(statement, {**changes, "updated_by": updated_by})


# --- Departments, designations and locations (DATABASE §5.2) -----------------------
# The three tables share one shape, so one set of statements serves all of them.
# Table and column names come only from the StructureTable constants below.


class NameTaken(Exception):
    """An active row of the same table already has this name (DB-17)."""


@dataclass(frozen=True, slots=True)
class StructureTable:
    table: str
    name_column: str
    editable: tuple[str, ...]
    read_only: tuple[str, ...] = ()

    @property
    def returned(self) -> str:
        return ", ".join(("id", *self.editable, *self.read_only, "created_at", "updated_at"))

    @property
    def unique_index(self) -> str:
        return f"uq_{self.table}_organisation_id_{self.name_column}"


DEPARTMENTS = StructureTable("departments", "name", ("name", "code"))
DESIGNATIONS = StructureTable("designations", "title", ("title", "level"))
LOCATIONS = StructureTable("locations", "name", ("name", "city", "state_code"), ("country_code",))

_ACTIVE = "organisation_id = :organisation_id AND deleted_at IS NULL"


def _check_columns(spec: StructureTable, values: Mapping[str, object]) -> None:
    unknown = set(values) - set(spec.editable)
    if unknown:
        raise ValueError(f"Not editable in {spec.table}: {sorted(unknown)}")


async def list_rows(
    session: AsyncSession,
    spec: StructureTable,
    organisation_id: uuid.UUID,
    *,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    """Active rows by name; deleted rows are never listed."""
    params = {"organisation_id": organisation_id}
    total: int = (
        await session.execute(
            text(f"SELECT count(*) FROM {spec.table} WHERE {_ACTIVE}"),  # noqa: S608 - constants
            params,
        )
    ).scalar_one()
    rows = await session.execute(
        text(f"""
            SELECT {spec.returned} FROM {spec.table} WHERE {_ACTIVE}
            ORDER BY {spec.name_column}, id LIMIT :limit OFFSET :offset
        """),  # noqa: S608 - constants
        {**params, "limit": limit, "offset": offset},
    )
    return [dict(row) for row in rows.mappings()], total


async def active_row(
    session: AsyncSession, spec: StructureTable, organisation_id: uuid.UUID, row_id: uuid.UUID
) -> dict[str, object] | None:
    row = (
        (
            await session.execute(
                text(f"SELECT {spec.returned} FROM {spec.table} WHERE {_ACTIVE} AND id = :id"),  # noqa: S608 - constants
                {"organisation_id": organisation_id, "id": row_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


async def designation_titles(
    session: AsyncSession, organisation_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Titles of the given designations, deleted ones included."""
    rows = await session.execute(
        text("""
            SELECT id, title FROM designations
            WHERE organisation_id = :organisation_id AND id = ANY(:ids)
        """),
        {"organisation_id": organisation_id, "ids": ids},
    )
    return {row.id: row.title for row in rows}


async def insert_row(
    session: AsyncSession,
    spec: StructureTable,
    organisation_id: uuid.UUID,
    values: Mapping[str, object],
    *,
    actor: uuid.UUID,
) -> dict[str, object]:
    """Insert an active row. Raises NameTaken if an active row has the name."""
    _check_columns(spec, values)
    columns = sorted(values)
    statement = text(f"""
        INSERT INTO {spec.table} (organisation_id, created_by, updated_by, {", ".join(columns)})
        VALUES (:organisation_id, :actor, :actor, {", ".join(f":{c}" for c in columns)})
        ON CONFLICT (organisation_id, {spec.name_column}) WHERE deleted_at IS NULL DO NOTHING
        RETURNING {spec.returned}
    """)  # noqa: S608 - names checked against the StructureTable constants
    row = (
        (
            await session.execute(
                statement, {**values, "organisation_id": organisation_id, "actor": actor}
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise NameTaken
    return dict(row)


async def update_row(
    session: AsyncSession,
    spec: StructureTable,
    organisation_id: uuid.UUID,
    row_id: uuid.UUID,
    changes: Mapping[str, object],
    *,
    actor: uuid.UUID,
) -> dict[str, object]:
    """Change an active row the caller has read. Raises NameTaken on a duplicate name."""
    _check_columns(spec, changes)
    assignments = ", ".join(f"{column} = :{column}" for column in sorted(changes))
    statement = text(f"""
        UPDATE {spec.table} SET {assignments}, updated_by = :actor
        WHERE {_ACTIVE} AND id = :id RETURNING {spec.returned}
    """)  # noqa: S608 - names checked against the StructureTable constants
    params = {**changes, "organisation_id": organisation_id, "id": row_id, "actor": actor}
    try:
        async with session.begin_nested():
            row = (await session.execute(statement, params)).mappings().one()
    except IntegrityError as error:
        if spec.unique_index in str(error.orig):
            raise NameTaken from error
        raise
    return dict(row)


async def soft_delete(
    session: AsyncSession,
    spec: StructureTable,
    organisation_id: uuid.UUID,
    row_id: uuid.UUID,
    *,
    actor: uuid.UUID,
) -> bool:
    """Mark an active row deleted. False if there is no such active row."""
    result = await session.execute(
        text(f"""
            UPDATE {spec.table} SET deleted_at = now(), updated_by = :actor
            WHERE {_ACTIVE} AND id = :id RETURNING id
        """),  # noqa: S608 - constants
        {"organisation_id": organisation_id, "id": row_id, "actor": actor},
    )
    return result.scalar_one_or_none() is not None
