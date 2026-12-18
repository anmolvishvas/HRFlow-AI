"""Employee records (PRD FR-EMP-03..05, FR-EMP-12; API §5.2).

Only HR Managers create employees (PRD §14, H1). A new employee starts in
`onboarding`, gets a `joining` job history entry, and can be invited to log in
with the Employee role in the same transaction (API-22).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, email
from app.core.audit import AuditActor
from app.core.auth import Principal
from app.core.db import Database
from app.core.errors import Conflict, FieldError, ValidationError
from app.core.permissions import EMPLOYEES_EMPLOYEE_CREATE, Role, Scope, require
from app.modules.auth import service as auth_service
from app.modules.auth.service import AuthDeps
from app.modules.employees import repository
from app.modules.employees.schemas import CreateEmployeeRequest, Employee, EmployeeStatus
from app.modules.organisation import service as organisation_service

STRUCTURE_UNAVAILABLE = {
    "department_id": "Choose an existing department.",
    "designation_id": "Choose an existing designation.",
    "location_id": "Choose an existing location.",
}
MANAGER_UNAVAILABLE = "Choose a current employee as the manager."
PROBATION_BEFORE_JOINING = "The probation end date cannot be before the joining date."
TAKEN = {
    "employee_code": "An employee with this code already exists.",
    "work_email": "An employee with this work email already exists.",
}


@dataclass(frozen=True, slots=True)
class EmployeesDeps:
    db: Database
    auth: AuthDeps


def _actor(principal: Principal) -> AuditActor:
    return AuditActor(user_id=principal.user_id, roles=tuple(sorted(principal.roles)))


async def _check_references(
    session: AsyncSession, organisation_id: uuid.UUID, body: CreateEmployeeRequest
) -> None:
    """Reject unusable structure rows and managers, and a probation end before joining,
    as field errors (422) rather than database errors."""
    errors = [
        FieldError(field, "not_found", STRUCTURE_UNAVAILABLE[field])
        for field in await organisation_service.inactive_structure(
            session,
            organisation_id,
            department_id=body.department_id,
            designation_id=body.designation_id,
            location_id=body.location_id,
        )
    ]
    if body.manager_id is not None:
        status = await repository.manager_status(session, organisation_id, body.manager_id)
        if status is None or status == EmployeeStatus.EXITED:
            errors.append(FieldError("manager_id", "not_found", MANAGER_UNAVAILABLE))
    if body.probation_end_date is not None and body.probation_end_date < body.date_of_joining:
        errors.append(FieldError("probation_end_date", "before_joining", PROBATION_BEFORE_JOINING))
    if errors:
        raise ValidationError(*errors)


async def create_employee(
    deps: EmployeesDeps, principal: Principal, body: CreateEmployeeRequest, *, now: datetime
) -> Employee:
    """Create an `onboarding` employee (FR-EMP-03, H1; API-22).

    In one transaction: the employee, a `joining` job history entry effective on
    the joining date, an audit entry with the values set (FR-EMP-12) and, with
    `invite`, a login for the work email with the Employee role and its invite
    email. A taken code or work email, or a work email that already has a login
    anywhere, is a 409 and creates nothing.
    """
    require(principal.roles, EMPLOYEES_EMPLOYEE_CREATE, Scope.ORG)
    organisation_id = principal.organisation_id
    values = body.model_dump(exclude={"invite"})
    async with deps.db.transaction(principal.tenant_context) as session:
        await _check_references(session, organisation_id, body)
        row = await repository.insert_employee(
            session, organisation_id, values, actor=principal.user_id
        )
        if row is None:
            taken = await repository.taken_fields(
                session,
                organisation_id,
                employee_code=body.employee_code,
                work_email=body.work_email,
            )
            raise Conflict(" ".join(TAKEN[field] for field in taken))
        employee_id = uuid.UUID(str(row["id"]))
        if body.invite:
            user_id = await auth_service.invite_in_transaction(
                deps.auth,
                session,
                principal.tenant_context,
                address=body.work_email,
                roles=[Role.EMPLOYEE.value],
                invited_by=principal.user_id,
                actor=_actor(principal),
                now=now,
            )
            row = await repository.link_user(session, employee_id, user_id)
        await repository.insert_job_history(
            session,
            organisation_id,
            row,
            effective_from=body.date_of_joining,
            change_reason="joining",
            actor=principal.user_id,
        )
        employee = Employee.model_validate(row)
        await audit.record(
            session,
            actor=_actor(principal),
            action="employees.employee.create",
            entity_type="employee",
            entity_id=employee_id,
            changes=audit.summarise_changes(
                {}, employee.model_dump(exclude={"id", "version", "created_at", "updated_at"})
            ),
        )
    if body.invite:
        await email.nudge_sender(deps.auth.queue)
    return employee
