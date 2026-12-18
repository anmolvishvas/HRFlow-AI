"""HTTP routes for employees (API §5.2).

Create answers 201 with the employee and a `Location` header for its profile.
`GET /employees/{id}` returns the view the caller may see (API-24).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Request, Response, status

from app.core.auth import CurrentUser
from app.core.permissions import (
    EMPLOYEES_DIRECTORY_READ,
    EMPLOYEES_EMPLOYEE_CREATE,
    EMPLOYEES_SENSITIVE_MANAGE,
)
from app.core.routing import API_PREFIX, declare
from app.core.security import FieldCipher
from app.modules.auth.service import AuthDeps
from app.modules.employees import service
from app.modules.employees.schemas import (
    CreateEmployeeRequest,
    Employee,
    EmployeeSensitiveSummary,
    EmployeeSensitiveValues,
    EmployeeView,
)
from app.modules.employees.service import EmployeesDeps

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


@router.get("/{employee_id}", openapi_extra=declare(EMPLOYEES_DIRECTORY_READ))
async def get_employee(
    employee_id: Annotated[uuid.UUID, Path()], request: Request, principal: CurrentUser
) -> EmployeeView:
    return await service.get_employee(_deps(request), principal, employee_id)


@router.patch("/{employee_id}/sensitive", openapi_extra=declare(EMPLOYEES_SENSITIVE_MANAGE))
async def update_sensitive(
    employee_id: Annotated[uuid.UUID, Path()],
    body: EmployeeSensitiveValues,
    request: Request,
    principal: CurrentUser,
) -> EmployeeSensitiveSummary:
    return await service.update_sensitive(_deps(request), principal, employee_id, body)
