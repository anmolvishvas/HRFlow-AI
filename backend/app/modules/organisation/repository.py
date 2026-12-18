"""SQL for `organisation_settings`, run as `hrflow_app` in the tenant's context
(DATABASE §5.1). RLS limits every statement to the current organisation."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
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
