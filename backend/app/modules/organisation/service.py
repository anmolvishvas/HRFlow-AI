"""Organisation settings (PRD FR-EMP-01, FR-ADM-01; API §5.2).

Every tenant has exactly one settings row. It is created with the defaults below
when the organisation is created (DATABASE §11.2), so readers can rely on it.
Org Admins change the settings; HR Managers read them. AI settings live in the
same row but are served by the AI administration endpoints (API §6.1).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import AuditActor
from app.core.auth import Principal
from app.core.db import Database
from app.core.errors import FieldError, NotFound, ValidationError
from app.core.permissions import (
    ORGANISATION_SETTINGS_MANAGE,
    ORGANISATION_SETTINGS_READ,
    Scope,
    require,
)
from app.core.tenancy import TenantContext
from app.modules.organisation import repository
from app.modules.organisation.repository import SettingsRow
from app.modules.organisation.schemas import (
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
