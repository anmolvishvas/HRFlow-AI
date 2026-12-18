"""Organisation settings (PRD FR-EMP-01, FR-ADM-01; API §5.2).

Every tenant has exactly one settings row. It is created with the defaults below
when the organisation is created (DATABASE §11.2), so readers can rely on it.
Org Admins change the settings; HR Managers read them. AI settings live in the
same row but are served by the AI administration endpoints (API §6.1).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import AuditActor
from app.core.auth import Principal
from app.core.db import Database
from app.core.errors import Conflict, FieldError, NotFound, ValidationError
from app.core.permissions import (
    ORGANISATION_SETTINGS_MANAGE,
    ORGANISATION_SETTINGS_READ,
    ORGANISATION_STRUCTURE_MANAGE,
    ORGANISATION_STRUCTURE_READ,
    Scope,
    require,
)
from app.core.routing import Page
from app.core.tenancy import TenantContext
from app.modules.organisation import repository
from app.modules.organisation.repository import NameTaken, SettingsRow, StructureTable
from app.modules.organisation.schemas import (
    Department,
    Designation,
    Location,
    LopProrationMethod,
    OrganisationSettings,
    RetentionSettings,
    UpdateOrganisationSettingsRequest,
)

# Tenant defaults for the columns with no database default (DATABASE §11.2).
DEFAULT_LOP_PRORATION_METHOD = LopProrationMethod.CALENDAR_DAYS
# PRD D-16 and FR-LLM-07: 2 million tokens per tenant per month.
DEFAULT_AI_MONTHLY_TOKEN_BUDGET = 2_000_000

HALF_DAY_NOT_SHORTER = "A half day must be shorter than a full day."


@dataclass(frozen=True, slots=True)
class OrganisationDeps:
    db: Database


def _actor(principal: Principal) -> AuditActor:
    return AuditActor(user_id=principal.user_id, roles=tuple(sorted(principal.roles)))


def _view(row: SettingsRow) -> OrganisationSettings:
    return OrganisationSettings(
        timezone=row.timezone,
        currency=row.currency,
        financial_year_start_month=row.financial_year_start_month,
        leave_year_start_month=row.leave_year_start_month,
        working_days=row.working_days,
        full_day_min_minutes=row.full_day_min_minutes,
        half_day_min_minutes=row.half_day_min_minutes,
        lop_proration_method=LopProrationMethod(row.lop_proration_method),
        retention_days=RetentionSettings.model_validate(row.retention_days),
        updated_at=row.updated_at,
    )


async def create_defaults(deps: OrganisationDeps, organisation_id: uuid.UUID) -> bool:
    """Create a new organisation's settings with the tenant defaults (DATABASE §11.2).

    Runs in the organisation's context with no user. Returns False, changing
    nothing, if the organisation already has settings.
    """
    async with deps.db.transaction(TenantContext(organisation_id)) as session:
        return await repository.insert_defaults(
            session,
            organisation_id,
            lop_proration_method=DEFAULT_LOP_PRORATION_METHOD.value,
            ai_monthly_token_budget=DEFAULT_AI_MONTHLY_TOKEN_BUDGET,
            retention_days=RetentionSettings().model_dump(),
        )


async def discard_defaults(deps: OrganisationDeps, organisation_id: uuid.UUID) -> None:
    """Remove the settings of an organisation whose creation is being undone (DB-15)."""
    async with deps.db.transaction(TenantContext(organisation_id)) as session:
        await repository.delete_settings(session, organisation_id)


async def _current(session: AsyncSession, *, for_update: bool = False) -> SettingsRow:
    row = await repository.settings(session, for_update=for_update)
    if row is None:
        raise NotFound  # only an organisation created before tenant defaults existed
    return row


def _check_day_lengths(current: SettingsRow, body: UpdateOrganisationSettingsRequest) -> None:
    half = body.half_day_min_minutes or current.half_day_min_minutes
    full = body.full_day_min_minutes or current.full_day_min_minutes
    if half < full:
        return
    # Point at the field the client sent; the half day when both were sent.
    field = (
        "half_day_min_minutes" if body.half_day_min_minutes is not None else "full_day_min_minutes"
    )
    raise ValidationError(FieldError(field, "half_day_not_shorter", HALF_DAY_NOT_SHORTER))


async def get_settings(deps: OrganisationDeps, principal: Principal) -> OrganisationSettings:
    """The organisation's settings (FR-EMP-01, FR-ADM-01)."""
    require(principal.roles, ORGANISATION_SETTINGS_READ, Scope.ORG)
    async with deps.db.transaction(principal.tenant_context) as session:
        return _view(await _current(session))


async def update_settings(
    deps: OrganisationDeps, principal: Principal, body: UpdateOrganisationSettingsRequest
) -> OrganisationSettings:
    """Change the fields sent (FR-ADM-01). Audited with the old and new values.

    Sending the current values changes nothing and writes no audit entry.
    """
    require(principal.roles, ORGANISATION_SETTINGS_MANAGE, Scope.ORG)
    sent = body.model_dump(exclude_unset=True, mode="json")
    async with deps.db.transaction(principal.tenant_context) as session:
        current = await _current(session, for_update=True)
        before = _view(current).model_dump(mode="json", exclude={"updated_at", "currency"})
        changes = {field: value for field, value in sent.items() if before[field] != value}
        _check_day_lengths(current, body)
        if not changes:
            return _view(current)
        await repository.update_settings(session, changes, updated_by=principal.user_id)
        await audit.record(
            session,
            actor=_actor(principal),
            action="organisation.settings.update",
            entity_type="organisation_settings",
            entity_id=principal.organisation_id,
            changes=audit.summarise_changes({field: before[field] for field in changes}, changes),
        )
        return _view(await _current(session))


# --- Departments, designations and locations (FR-EMP-02; API §5.2) -----------------
# Every signed-in tenant user reads them; Org Admins and HR Managers change them.
# Deleting is a soft delete. FR-EMP-02 blocks deleting a row employees still use;
# that check is not built yet.


@dataclass(frozen=True, slots=True)
class StructureKind[T: BaseModel]:
    spec: StructureTable
    view: type[T]
    entity: str


DEPARTMENT = StructureKind(repository.DEPARTMENTS, Department, "department")
DESIGNATION = StructureKind(repository.DESIGNATIONS, Designation, "designation")
LOCATION = StructureKind(repository.LOCATIONS, Location, "location")


def _name_taken(kind: StructureKind[BaseModel]) -> Conflict:
    return Conflict(f"A {kind.entity} with this {kind.spec.name_column} already exists.")


async def list_structure[T: BaseModel](
    deps: OrganisationDeps,
    principal: Principal,
    kind: StructureKind[T],
    *,
    page: int,
    page_size: int,
) -> Page[T]:
    """Active rows, by name (FR-EMP-02)."""
    require(principal.roles, ORGANISATION_STRUCTURE_READ, Scope.ORG)
    async with deps.db.transaction(principal.tenant_context) as session:
        rows, total = await repository.list_rows(
            session,
            kind.spec,
            principal.organisation_id,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
    items = [kind.view.model_validate(row) for row in rows]
    return Page(items=items, page=page, page_size=page_size, total=total)


async def create_structure[T: BaseModel](
    deps: OrganisationDeps, principal: Principal, kind: StructureKind[T], body: BaseModel
) -> T:
    """Add a row (FR-EMP-02). A name used by an active row is a 409. Audited."""
    require(principal.roles, ORGANISATION_STRUCTURE_MANAGE, Scope.ORG)
    values = body.model_dump()
    async with deps.db.transaction(principal.tenant_context) as session:
        try:
            row = await repository.insert_row(
                session, kind.spec, principal.organisation_id, values, actor=principal.user_id
            )
        except NameTaken as error:
            raise _name_taken(kind) from error
        await audit.record(
            session,
            actor=_actor(principal),
            action=f"organisation.{kind.entity}.create",
            entity_type=kind.entity,
            entity_id=str(row["id"]),
            changes={key: value for key, value in values.items() if value is not None},
        )
    return kind.view.model_validate(row)


async def update_structure[T: BaseModel](
    deps: OrganisationDeps,
    principal: Principal,
    kind: StructureKind[T],
    row_id: uuid.UUID,
    body: BaseModel,
) -> T:
    """Change the fields sent (FR-EMP-02). Sending the current values changes
    nothing and writes no audit entry. Another organisation's or a deleted row is 404."""
    require(principal.roles, ORGANISATION_STRUCTURE_MANAGE, Scope.ORG)
    sent = body.model_dump(exclude_unset=True)
    async with deps.db.transaction(principal.tenant_context) as session:
        current = await repository.active_row(session, kind.spec, principal.organisation_id, row_id)
        if current is None:
            raise NotFound
        changes = {field: value for field, value in sent.items() if current[field] != value}
        if not changes:
            return kind.view.model_validate(current)
        try:
            row = await repository.update_row(
                session,
                kind.spec,
                principal.organisation_id,
                row_id,
                changes,
                actor=principal.user_id,
            )
        except NameTaken as error:
            raise _name_taken(kind) from error
        await audit.record(
            session,
            actor=_actor(principal),
            action=f"organisation.{kind.entity}.update",
            entity_type=kind.entity,
            entity_id=str(row_id),
            changes=audit.summarise_changes({f: current[f] for f in changes}, changes),
        )
    return kind.view.model_validate(row)


async def delete_structure(
    deps: OrganisationDeps, principal: Principal, kind: StructureKind[BaseModel], row_id: uuid.UUID
) -> None:
    """Soft-delete a row (FR-EMP-02). Unknown, deleted or another organisation's is 404."""
    require(principal.roles, ORGANISATION_STRUCTURE_MANAGE, Scope.ORG)
    async with deps.db.transaction(principal.tenant_context) as session:
        if not await repository.soft_delete(
            session, kind.spec, principal.organisation_id, row_id, actor=principal.user_id
        ):
            raise NotFound
        await audit.record(
            session,
            actor=_actor(principal),
            action=f"organisation.{kind.entity}.delete",
            entity_type=kind.entity,
            entity_id=str(row_id),
        )


async def local_date(session: AsyncSession, now: datetime) -> date:
    """Today's date in the organisation's timezone (FR-EMP-01).

    Runs in the caller's transaction (used by `employees`, API-27).
    """
    return now.astimezone(ZoneInfo((await _current(session)).timezone)).date()


async def designation_titles(
    session: AsyncSession, organisation_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Designation titles by ID, deleted designations included, so a record that
    still points at one keeps its title.

    Runs in the caller's transaction (used by `employees` for the org chart, API-31).
    """
    return await repository.designation_titles(session, organisation_id, ids) if ids else {}


async def inactive_structure(
    session: AsyncSession,
    organisation_id: uuid.UUID,
    *,
    department_id: uuid.UUID,
    designation_id: uuid.UUID,
    location_id: uuid.UUID,
) -> list[str]:
    """The fields whose department, designation or location is unknown, deleted or
    another organisation's, in that order; empty when all three are usable.

    Runs in the caller's transaction (used by `employees`, API-22).
    """
    references = (
        ("department_id", DEPARTMENT, department_id),
        ("designation_id", DESIGNATION, designation_id),
        ("location_id", LOCATION, location_id),
    )
    return [
        field
        for field, kind, row_id in references
        if await repository.active_row(session, kind.spec, organisation_id, row_id) is None
    ]
