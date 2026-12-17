"""SQL for the platform module, run as `hrflow_platform` (DATABASE §8.1).

The platform role reads tenants through `platform.v_tenant_overview` (counts only)
and writes `organisations`. It has no grant on any employee table.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

TENANT_SORTS = {
    "created_at": "t.created_at, t.id",
    "-created_at": "t.created_at DESC, t.id DESC",
    "name": "t.name, t.id",
    "-name": "t.name DESC, t.id DESC",
}
_COLUMNS = (
    "t.id, t.name, t.slug::text AS slug, t.status, t.active_users, t.invited_users, "
    "t.created_at, t.updated_at"
)


@dataclass(frozen=True, slots=True)
class TenantRow:
    id: uuid.UUID
    name: str
    slug: str
    status: str
    active_users: int
    invited_users: int
    created_at: datetime
    updated_at: datetime


def _tenant_row(row: RowMapping) -> TenantRow:
    return TenantRow(
        id=row["id"],
        name=row["name"],
        slug=row["slug"],
        status=row["status"],
        active_users=row["active_users"],
        invited_users=row["invited_users"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


async def list_tenants(
    session: AsyncSession, *, statuses: list[str], sort: str, limit: int, offset: int
) -> tuple[list[TenantRow], int]:
    """A page of tenants and the total."""
    order_by = TENANT_SORTS[sort]
    where = "WHERE t.status = ANY(CAST(:statuses AS text[]))" if statuses else ""
    rows = (
        (
            await session.execute(
                # Only whitelisted fragments are formatted in; values are bound.
                text(f"""
                SELECT {_COLUMNS}, count(*) OVER () AS total
                FROM platform.v_tenant_overview t {where}
                ORDER BY {order_by} LIMIT :limit OFFSET :offset
            """),  # noqa: S608 - fragments come from TENANT_SORTS and constants only
                {"statuses": statuses, "limit": limit, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    if rows:
        return [_tenant_row(row) for row in rows], int(rows[0]["total"])
    total: int = (
        await session.execute(
            text(f"SELECT count(*) FROM platform.v_tenant_overview t {where}"),  # noqa: S608 - constant fragment
            {"statuses": statuses},
        )
    ).scalar_one()
    return [], total


async def tenant(session: AsyncSession, tenant_id: uuid.UUID) -> TenantRow | None:
    row = (
        (
            await session.execute(
                text(f"SELECT {_COLUMNS} FROM platform.v_tenant_overview t WHERE t.id = :id"),  # noqa: S608 - constant columns
                {"id": tenant_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return _tenant_row(row) if row is not None else None


async def insert_organisation(session: AsyncSession, name: str, slug: str) -> uuid.UUID | None:
    """Add an active organisation; None if the slug is taken."""
    organisation_id: uuid.UUID | None = (
        await session.execute(
            text("""
                INSERT INTO organisations (name, slug) VALUES (:name, :slug)
                ON CONFLICT (slug) DO NOTHING
                RETURNING id
            """),
            {"name": name, "slug": slug},
        )
    ).scalar_one_or_none()
    return organisation_id


async def delete_organisation(session: AsyncSession, organisation_id: uuid.UUID) -> None:
    """Remove an organisation that holds no rows (DB-15: undoes a failed create)."""
    await session.execute(text("DELETE FROM organisations WHERE id = :id"), {"id": organisation_id})


async def set_status(session: AsyncSession, organisation_id: uuid.UUID, status: str) -> None:
    await session.execute(
        text("UPDATE organisations SET status = :status, updated_at = now() WHERE id = :id"),
        {"status": status, "id": organisation_id},
    )
