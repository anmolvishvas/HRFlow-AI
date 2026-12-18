"""HTTP routes for the Super Admin console (API §14). Every route depends on
`PlatformAdmin`: tenant users get 404, and a Super Admin who has not replaced the
bootstrap password gets 403 (API §3.2; DB-14)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.core.auth import PlatformAdmin
from app.core.permissions import PLATFORM_TENANT_MANAGE
from app.core.routing import (
    API_PREFIX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    declare,
    only_query_params,
)
from app.modules.auth.service import AuthDeps
from app.modules.organisation.service import OrganisationDeps
from app.modules.platform import service
from app.modules.platform.schemas import (
    CreateTenantRequest,
    TenantSort,
    TenantStatus,
    TenantSummary,
    UpdateTenantRequest,
)
from app.modules.platform.service import PlatformDeps

router = APIRouter(prefix=f"{API_PREFIX}/platform/tenants", tags=["platform"])


def _deps(request: Request) -> PlatformDeps:
    state = request.app.state
    return PlatformDeps(
        platform_db=state.platform_db,
        auth=AuthDeps(
            db=state.db,
            platform_db=state.platform_db,
            redis=state.redis,
            settings=state.settings,
            queue=state.queue,
        ),
        organisation=OrganisationDeps(db=state.db),
    )


@router.get(
    "",
    dependencies=[Depends(only_query_params("page", "page_size", "status", "sort"))],
    openapi_extra=declare(PLATFORM_TENANT_MANAGE),
)
async def list_tenants(
    request: Request,
    principal: PlatformAdmin,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    status_filter: Annotated[list[TenantStatus] | None, Query(alias="status")] = None,
    sort: TenantSort = TenantSort.CREATED_AT_DESC,
) -> Page[TenantSummary]:
    return await service.list_tenants(
        _deps(request),
        principal,
        page=page,
        page_size=page_size,
        statuses=status_filter or [],
        sort=sort,
    )


@router.post("", status_code=status.HTTP_201_CREATED, openapi_extra=declare(PLATFORM_TENANT_MANAGE))
async def create_tenant(
    body: CreateTenantRequest, request: Request, principal: PlatformAdmin
) -> TenantSummary:
    return await service.create_tenant(_deps(request), principal, body, now=datetime.now(UTC))


@router.patch("/{tenant_id}", openapi_extra=declare(PLATFORM_TENANT_MANAGE))
async def update_tenant(
    tenant_id: Annotated[uuid.UUID, Path()],
    body: UpdateTenantRequest,
    request: Request,
    principal: PlatformAdmin,
) -> TenantSummary:
    return await service.update_tenant(_deps(request), principal, tenant_id, body)
