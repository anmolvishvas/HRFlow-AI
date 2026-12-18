"""HTTP routes for employees (API §5.2).

Create answers 201 with the employee and a `Location` header for its profile.
`GET /employees/{id}` returns the view the caller may see (API-24). A revealed
Restricted value is sent with `Cache-Control: no-store` (API §5.2, API-26).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.core.auth import CurrentUser
from app.core.permissions import (
    EMPLOYEES_DIRECTORY_READ,
    EMPLOYEES_EMPLOYEE_CREATE,
    EMPLOYEES_EMPLOYEE_UPDATE,
    EMPLOYEES_JOB_HISTORY_READ,
    EMPLOYEES_SENSITIVE_MANAGE,
    EMPLOYEES_SENSITIVE_REVEAL,
    EMPLOYEES_STATUS_CHANGE,
)
from app.core.routing import (
    API_PREFIX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    declare,
    only_query_params,
)
from app.core.security import FieldCipher
from app.modules.auth.service import AuthDeps
from app.modules.employees import service
from app.modules.employees.schemas import (
    CreateEmployeeRequest,
    Employee,
    EmployeeDirectoryItem,
    EmployeeSensitiveSummary,
    EmployeeSensitiveValues,
    EmployeeSort,
    EmployeeStatus,
    EmployeeView,
    JobHistoryEntry,
    OrgChart,
    RevealedValue,
    SensitiveField,
    StatusChangeRequest,
    UpdateEmployeeRequest,
)
from app.modules.employees.service import DirectoryQuery, EmployeesDeps

router = APIRouter(prefix=f"{API_PREFIX}/employees", tags=["employees"])


def _deps(request: Request) -> EmployeesDeps:
    state = request.app.state
    return EmployeesDeps(
        db=state.db,
        auth=AuthDeps(
            db=state.db,
            platform_db=state.platform_db,
            redis=state.redis,
            settings=state.settings,
            queue=state.queue,
        ),
        cipher=FieldCipher.from_settings(state.settings),
    )


IdFilter = Annotated[list[uuid.UUID] | None, Query()]
DIRECTORY_PARAMS = (
    "q", "department_id", "designation_id", "location_id", "manager_id", "status", "sort",
    "page", "page_size",
)  # fmt: skip


@router.get(
    "",
    dependencies=[Depends(only_query_params(*DIRECTORY_PARAMS))],
    openapi_extra=declare(EMPLOYEES_DIRECTORY_READ),
)
async def list_employees(
    request: Request,
    principal: CurrentUser,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    department_id: IdFilter = None,
    designation_id: IdFilter = None,
    location_id: IdFilter = None,
    manager_id: IdFilter = None,
    status_filter: Annotated[list[EmployeeStatus] | None, Query(alias="status")] = None,
    sort: EmployeeSort = EmployeeSort.NAME,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> Page[EmployeeDirectoryItem]:
    query = DirectoryQuery(
        search=q,
        department_ids=department_id or [],
        designation_ids=designation_id or [],
        location_ids=location_id or [],
        manager_ids=manager_id or [],
        statuses=status_filter or [],
    )
    return await service.list_directory(
        _deps(request), principal, query, sort=sort, page=page, page_size=page_size
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    openapi_extra=declare(EMPLOYEES_EMPLOYEE_CREATE),
)
async def create_employee(
    body: CreateEmployeeRequest, request: Request, response: Response, principal: CurrentUser
) -> Employee:
    employee = await service.create_employee(_deps(request), principal, body, now=datetime.now(UTC))
    response.headers["Location"] = f"{router.prefix}/{employee.id}"
    return employee


# Declared before `/{employee_id}`, which would otherwise take "org-chart" as an ID.
@router.get(
    "/org-chart",
    dependencies=[Depends(only_query_params("root_id"))],
    openapi_extra=declare(EMPLOYEES_DIRECTORY_READ),
)
async def org_chart(
    request: Request,
    principal: CurrentUser,
    root_id: Annotated[uuid.UUID | None, Query()] = None,
) -> OrgChart:
    return await service.org_chart(_deps(request), principal, root_id)


@router.get("/{employee_id}", openapi_extra=declare(EMPLOYEES_DIRECTORY_READ))
async def get_employee(
    employee_id: Annotated[uuid.UUID, Path()], request: Request, principal: CurrentUser
) -> EmployeeView:
    return await service.get_employee(_deps(request), principal, employee_id)


@router.get(
    "/{employee_id}/job-history",
    dependencies=[Depends(only_query_params("page", "page_size"))],
    openapi_extra=declare(EMPLOYEES_JOB_HISTORY_READ),
)
async def list_job_history(
    employee_id: Annotated[uuid.UUID, Path()],
    request: Request,
    principal: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> Page[JobHistoryEntry]:
    return await service.list_job_history(
        _deps(request), principal, employee_id, page=page, page_size=page_size
    )


@router.patch("/{employee_id}", openapi_extra=declare(EMPLOYEES_EMPLOYEE_UPDATE))
async def update_employee(
    employee_id: Annotated[uuid.UUID, Path()],
    body: UpdateEmployeeRequest,
    request: Request,
    principal: CurrentUser,
) -> EmployeeView:
    return await service.update_employee(
        _deps(request), principal, employee_id, body, now=datetime.now(UTC)
    )


@router.post("/{employee_id}/status", openapi_extra=declare(EMPLOYEES_STATUS_CHANGE))
async def change_status(
    employee_id: Annotated[uuid.UUID, Path()],
    body: StatusChangeRequest,
    request: Request,
    principal: CurrentUser,
) -> EmployeeView:
    return await service.change_status(
        _deps(request), principal, employee_id, body, now=datetime.now(UTC)
    )


@router.patch("/{employee_id}/sensitive", openapi_extra=declare(EMPLOYEES_SENSITIVE_MANAGE))
async def update_sensitive(
    employee_id: Annotated[uuid.UUID, Path()],
    body: EmployeeSensitiveValues,
    request: Request,
    principal: CurrentUser,
) -> EmployeeSensitiveSummary:
    return await service.update_sensitive(_deps(request), principal, employee_id, body)


@router.post(
    "/{employee_id}/sensitive/{field}/reveal",
    openapi_extra=declare(EMPLOYEES_SENSITIVE_REVEAL),
)
async def reveal_sensitive(
    employee_id: Annotated[uuid.UUID, Path()],
    field: Annotated[SensitiveField, Path()],
    request: Request,
    response: Response,
    principal: CurrentUser,
) -> RevealedValue:
    revealed = await service.reveal_sensitive(_deps(request), principal, employee_id, field)
    response.headers["Cache-Control"] = "no-store"
    return revealed
