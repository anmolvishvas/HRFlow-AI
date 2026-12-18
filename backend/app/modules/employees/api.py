"""HTTP routes for employees (API §5.2).

There is no `GET /employees/{id}` yet, so create sends no `Location` header; the
body has the employee (API-22).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Request, status

from app.core.auth import CurrentUser
from app.core.permissions import EMPLOYEES_EMPLOYEE_CREATE, EMPLOYEES_SENSITIVE_MANAGE
from app.core.routing import API_PREFIX, declare
from app.core.security import FieldCipher
from app.modules.auth.service import AuthDeps
from app.modules.employees import service
from app.modules.employees.schemas import (
    CreateEmployeeRequest,
    Employee,
    EmployeeSensitiveSummary,
    EmployeeSensitiveValues,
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
    body: CreateEmployeeRequest, request: Request, principal: CurrentUser
) -> Employee:
    return await service.create_employee(_deps(request), principal, body, now=datetime.now(UTC))


@router.patch("/{employee_id}/sensitive", openapi_extra=declare(EMPLOYEES_SENSITIVE_MANAGE))
async def update_sensitive(
    employee_id: Annotated[uuid.UUID, Path()],
    body: EmployeeSensitiveValues,
    request: Request,
    principal: CurrentUser,
) -> EmployeeSensitiveSummary:
    return await service.update_sensitive(_deps(request), principal, employee_id, body)
