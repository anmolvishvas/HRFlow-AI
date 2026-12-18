"""Tenant management for Super Admins (PRD FR-AUTH-11, FR-ADM-02, journey J1).

A Super Admin creates, lists, suspends and reactivates tenants and sees metadata
only (name, status, user counts), never tenant employee data (PRD §4). Every
change is audited as a platform event, with no organisation.

Creating a tenant spans two roles: the organisation is written by the platform
role, then its default settings are created through the organisation module and
its first Org Admin is invited through the auth module, both in the new
organisation's tenant context. If either fails, what was created is removed and
the organisation is deleted again, so no tenant is left without settings or an
Org Admin (DB-15).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.core import audit
from app.core.audit import AuditActor
from app.core.auth import PlatformPrincipal, evict_organisation_principals
from app.core.db import PlatformDatabase
from app.core.errors import Conflict, NotFound
from app.core.permissions import PLATFORM_TENANT_MANAGE, Scope, require
from app.core.routing import Page
from app.modules.auth import service as auth_service
from app.modules.auth.service import AuthDeps
from app.modules.organisation import service as organisation_service
from app.modules.organisation.service import OrganisationDeps
from app.modules.platform import repository
from app.modules.platform.repository import TenantRow
from app.modules.platform.schemas import (
    CreateTenantRequest,
    TenantSort,
    TenantStatus,
    TenantSummary,
    UpdateTenantRequest,
)

SLUG_TAKEN = "This slug is already used by another tenant."
ADMIN_EMAIL_TAKEN = "This email address already has an account and cannot be the first Org Admin."


@dataclass(frozen=True, slots=True)
class PlatformDeps:
    platform_db: PlatformDatabase
    auth: AuthDeps
    organisation: OrganisationDeps


def _actor(principal: PlatformPrincipal) -> AuditActor:
    return AuditActor(user_id=principal.user_id, roles=tuple(sorted(principal.roles)))


def _summary(row: TenantRow) -> TenantSummary:
    return TenantSummary(
        id=row.id,
        name=row.name,
        slug=row.slug,
        status=TenantStatus(row.status),
        active_users=row.active_users,
        invited_users=row.invited_users,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def list_tenants(
    deps: PlatformDeps,
    principal: PlatformPrincipal,
    *,
    page: int,
    page_size: int,
    statuses: list[TenantStatus],
    sort: TenantSort,
) -> Page[TenantSummary]:
    """A page of tenants with metadata only (FR-AUTH-11)."""
    require(principal.roles, PLATFORM_TENANT_MANAGE, Scope.PLATFORM)
    async with deps.platform_db.transaction() as session:
        rows, total = await repository.list_tenants(
            session,
            statuses=[status.value for status in statuses],
            sort=sort.value,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
    return Page(items=[_summary(row) for row in rows], page=page, page_size=page_size, total=total)


async def _tenant(deps: PlatformDeps, tenant_id: uuid.UUID) -> TenantRow:
    async with deps.platform_db.transaction() as session:
        row = await repository.tenant(session, tenant_id)
    if row is None:
        raise NotFound
    return row


async def create_tenant(
    deps: PlatformDeps, principal: PlatformPrincipal, body: CreateTenantRequest, *, now: datetime
) -> TenantSummary:
    """Create an active tenant and invite its first Org Admin (FR-AUTH-11, J1)."""
    require(principal.roles, PLATFORM_TENANT_MANAGE, Scope.PLATFORM)
    # Checked first, so the common conflict never creates and deletes an organisation.
    if not await auth_service.email_available(deps.auth, body.admin_email):
        raise Conflict(ADMIN_EMAIL_TAKEN)
    async with deps.platform_db.transaction() as session:
        organisation_id = await repository.insert_organisation(session, body.name, body.slug)
    if organisation_id is None:
        raise Conflict(SLUG_TAKEN)

    try:
        await organisation_service.create_defaults(deps.organisation, organisation_id)
        await auth_service.invite_first_org_admin(
            deps.auth, organisation_id, body.admin_email, now=now
        )
    except Exception:
        # DB-15: the failed step rolled back; remove the defaults, then the organisation.
        await organisation_service.discard_defaults(deps.organisation, organisation_id)
        async with deps.platform_db.transaction() as session:
            await repository.delete_organisation(session, organisation_id)
        raise

    async with deps.platform_db.transaction() as session:
        await audit.record(
            session,
            actor=_actor(principal),
            action="platform.tenant.create",
            entity_type="organisation",
            entity_id=organisation_id,
            changes={"name": body.name, "slug": body.slug},
        )
    return _summary(await _tenant(deps, organisation_id))


async def update_tenant(
    deps: PlatformDeps,
    principal: PlatformPrincipal,
    tenant_id: uuid.UUID,
    body: UpdateTenantRequest,
) -> TenantSummary:
    """Suspend or reactivate a tenant (FR-AUTH-11).

    A suspension ends every session of the organisation's users at once: the
    request check refuses a suspended organisation, and its cached states are
    cleared. Setting the current status again changes nothing.
    """
    require(principal.roles, PLATFORM_TENANT_MANAGE, Scope.PLATFORM)
    current = await _tenant(deps, tenant_id)
    if current.status == body.status:
        return _summary(current)
    action = "suspend" if body.status is TenantStatus.SUSPENDED else "reactivate"
    async with deps.platform_db.transaction() as session:
        await repository.set_status(session, tenant_id, body.status.value)
        await audit.record(
            session,
            actor=_actor(principal),
            action=f"platform.tenant.{action}",
            entity_type="organisation",
            entity_id=tenant_id,
            changes=audit.summarise_changes(
                {"status": current.status}, {"status": body.status.value}
            ),
        )
    await evict_organisation_principals(deps.auth.redis, tenant_id)
    return _summary(await _tenant(deps, tenant_id))
