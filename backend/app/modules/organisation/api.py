"""HTTP routes for organisation settings and structure (API §5.2).

Departments, designations and locations are small lists with the same routes:
`GET` (paged, by name), `POST` (201), `PATCH /{id}` and `DELETE /{id}` (204).
There is no `GET /{id}`, so create sends no `Location` header; the body has the
row (API-20).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.core.auth import CurrentUser
from app.core.permissions import (
    ORGANISATION_SETTINGS_MANAGE,
    ORGANISATION_SETTINGS_READ,
    ORGANISATION_STRUCTURE_MANAGE,
    ORGANISATION_STRUCTURE_READ,
)
from app.core.routing import (
    API_PREFIX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    declare,
    only_query_params,
)
from app.modules.organisation import service
from app.modules.organisation.schemas import (
    CreateDepartmentRequest,
    CreateDesignationRequest,
    CreateLocationRequest,
    Department,
    Designation,
    Location,
    OrganisationSettings,
    UpdateDepartmentRequest,
    UpdateDesignationRequest,
    UpdateLocationRequest,
    UpdateOrganisationSettingsRequest,
)
from app.modules.organisation.service import (
    DEPARTMENT,
    DESIGNATION,
    LOCATION,
    OrganisationDeps,
)

router = APIRouter(prefix=f"{API_PREFIX}/organisation", tags=["organisation"])
structure_router = APIRouter(prefix=API_PREFIX, tags=["organisation"])

PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
RowId = Annotated[uuid.UUID, Path()]
PAGED = [Depends(only_query_params("page", "page_size"))]
READ = declare(ORGANISATION_STRUCTURE_READ)
MANAGE = declare(ORGANISATION_STRUCTURE_MANAGE)


def _deps(request: Request) -> OrganisationDeps:
    return OrganisationDeps(db=request.app.state.db)


@router.get("/settings", openapi_extra=declare(ORGANISATION_SETTINGS_READ))
async def get_settings(request: Request, principal: CurrentUser) -> OrganisationSettings:
    return await service.get_settings(_deps(request), principal)


@router.patch("/settings", openapi_extra=declare(ORGANISATION_SETTINGS_MANAGE))
async def update_settings(
    body: UpdateOrganisationSettingsRequest, request: Request, principal: CurrentUser
) -> OrganisationSettings:
    return await service.update_settings(_deps(request), principal, body)


# --- Departments ----------------------------------------------------------------------


@structure_router.get("/departments", dependencies=PAGED, openapi_extra=READ)
async def list_departments(
    request: Request,
    principal: CurrentUser,
    page: PageNumber = 1,
    page_size: PageSize = DEFAULT_PAGE_SIZE,
) -> Page[Department]:
    return await service.list_structure(
        _deps(request), principal, DEPARTMENT, page=page, page_size=page_size
    )


@structure_router.post("/departments", status_code=status.HTTP_201_CREATED, openapi_extra=MANAGE)
async def create_department(
    body: CreateDepartmentRequest, request: Request, principal: CurrentUser
) -> Department:
    return await service.create_structure(_deps(request), principal, DEPARTMENT, body)


@structure_router.patch("/departments/{department_id}", openapi_extra=MANAGE)
async def update_department(
    department_id: RowId, body: UpdateDepartmentRequest, request: Request, principal: CurrentUser
) -> Department:
    return await service.update_structure(
        _deps(request), principal, DEPARTMENT, department_id, body
    )


@structure_router.delete(
    "/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT, openapi_extra=MANAGE
)
async def delete_department(department_id: RowId, request: Request, principal: CurrentUser) -> None:
    await service.delete_structure(_deps(request), principal, DEPARTMENT, department_id)


# --- Designations ---------------------------------------------------------------------


@structure_router.get("/designations", dependencies=PAGED, openapi_extra=READ)
async def list_designations(
    request: Request,
    principal: CurrentUser,
    page: PageNumber = 1,
    page_size: PageSize = DEFAULT_PAGE_SIZE,
) -> Page[Designation]:
    return await service.list_structure(
        _deps(request), principal, DESIGNATION, page=page, page_size=page_size
    )


@structure_router.post("/designations", status_code=status.HTTP_201_CREATED, openapi_extra=MANAGE)
async def create_designation(
    body: CreateDesignationRequest, request: Request, principal: CurrentUser
) -> Designation:
    return await service.create_structure(_deps(request), principal, DESIGNATION, body)


@structure_router.patch("/designations/{designation_id}", openapi_extra=MANAGE)
async def update_designation(
    designation_id: RowId,
    body: UpdateDesignationRequest,
    request: Request,
    principal: CurrentUser,
) -> Designation:
    return await service.update_structure(
        _deps(request), principal, DESIGNATION, designation_id, body
    )


@structure_router.delete(
    "/designations/{designation_id}", status_code=status.HTTP_204_NO_CONTENT, openapi_extra=MANAGE
)
async def delete_designation(
    designation_id: RowId, request: Request, principal: CurrentUser
) -> None:
    await service.delete_structure(_deps(request), principal, DESIGNATION, designation_id)


# --- Locations ------------------------------------------------------------------------


@structure_router.get("/locations", dependencies=PAGED, openapi_extra=READ)
async def list_locations(
    request: Request,
    principal: CurrentUser,
    page: PageNumber = 1,
    page_size: PageSize = DEFAULT_PAGE_SIZE,
) -> Page[Location]:
    return await service.list_structure(
        _deps(request), principal, LOCATION, page=page, page_size=page_size
    )


@structure_router.post("/locations", status_code=status.HTTP_201_CREATED, openapi_extra=MANAGE)
async def create_location(
    body: CreateLocationRequest, request: Request, principal: CurrentUser
) -> Location:
    return await service.create_structure(_deps(request), principal, LOCATION, body)


@structure_router.patch("/locations/{location_id}", openapi_extra=MANAGE)
async def update_location(
    location_id: RowId, body: UpdateLocationRequest, request: Request, principal: CurrentUser
) -> Location:
    return await service.update_structure(_deps(request), principal, LOCATION, location_id, body)


@structure_router.delete(
    "/locations/{location_id}", status_code=status.HTTP_204_NO_CONTENT, openapi_extra=MANAGE
)
async def delete_location(location_id: RowId, request: Request, principal: CurrentUser) -> None:
    await service.delete_structure(_deps(request), principal, LOCATION, location_id)
