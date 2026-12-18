"""Employee records (PRD FR-EMP-03..05, FR-EMP-12; API §5.2).

Only HR Managers create employees (PRD §14, H1). A new employee starts in
`onboarding`, gets a `joining` job history entry, and can be invited to log in
with the Employee role in the same transaction (API-22).

Restricted fields (NFR-SEC-05, DATABASE §9.2) are encrypted with `FieldCipher`
before they reach the database, bound to their column, employee and
organisation. Only the last 4 characters of PAN, UAN, ESI number and bank
account are kept in clear, as hints. Audit entries record them as "changed".
"""

import uuid
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, email, ratelimit
from app.core.audit import AuditActor
from app.core.auth import Principal, evict_principal
from app.core.db import Database
from app.core.errors import Conflict, FieldError, Forbidden, NotFound, ValidationError
from app.core.permissions import (
    EMPLOYEES_CONTACT_UPDATE,
    EMPLOYEES_DIRECTORY_READ,
    EMPLOYEES_DIRECTORY_READ_INACTIVE,
    EMPLOYEES_EMPLOYEE_CREATE,
    EMPLOYEES_EMPLOYEE_READ,
    EMPLOYEES_EMPLOYEE_UPDATE,
    EMPLOYEES_JOB_HISTORY_READ,
    EMPLOYEES_SENSITIVE_MANAGE,
    EMPLOYEES_SENSITIVE_READ,
    EMPLOYEES_SENSITIVE_REVEAL,
    EMPLOYEES_STATUS_CHANGE,
    Role,
    Scope,
    has_permission,
    require,
)
from app.core.routing import Page
from app.core.security import FieldCipher, FieldContext
from app.core.tenancy import TenantContext
from app.modules.auth import service as auth_service
from app.modules.auth.service import AuthDeps
from app.modules.employees import repository
from app.modules.employees.schemas import (
    CreateEmployeeRequest,
    EmergencyContact,
    Employee,
    EmployeeDirectoryItem,
    EmployeeDirectoryView,
    EmployeeHRView,
    EmployeeProfileView,
    EmployeeSelfView,
    EmployeeSensitiveSummary,
    EmployeeSensitiveValues,
    EmployeeSort,
    EmployeeStatus,
    EmployeeView,
    JobHistoryEntry,
    OrgChart,
    OrgChartNode,
    RevealedValue,
    SensitiveField,
    StatusChangeRequest,
    UpdateEmployeeRequest,
)
from app.modules.organisation import service as organisation_service

STRUCTURE_UNAVAILABLE = {
    "department_id": "Choose an existing department.",
    "designation_id": "Choose an existing designation.",
    "location_id": "Choose an existing location.",
}
MANAGER_UNAVAILABLE = "Choose a current employee as the manager."
PROBATION_BEFORE_JOINING = "The probation end date cannot be before the joining date."
BORN_AFTER_JOINING = "The date of birth must be before the joining date."
NOT_RECORDED = "This field has no value for this employee."
STALE_EMPLOYEE = "This employee was changed by someone else. Reload and try again."
EXITED_UNCHANGEABLE = "An exited employee's record cannot be changed."
OWN_MANAGER = "An employee cannot be their own manager."
MANAGER_CYCLE = "This person reports to the employee, so they cannot be their manager."
JOB_FIELDS = frozenset(
    {"department_id", "designation_id", "location_id", "manager_id", "employment_type"}
)
JOB_CHANGE_DETAIL = {
    "change_reason": "Choose why the job changed.",
    "effective_from": "Enter the date the job change takes effect.",
}
NO_JOB_CHANGE = "Only give this with a change to a job field."
BEFORE_LATEST_CHANGE = "The date cannot be before the employee's latest job change."
HR_ONLY_FIELDS = "You can change only your own phone and emergency contact."
SELF_SERVICE_FIELDS = frozenset({"version", "phone", "emergency_contact"})
EFFECTIVE_IN_FUTURE = "The date cannot be after today, or after the joining date if that is later."
HINT_LENGTH = 4
TAKEN = {
    "employee_code": "An employee with this code already exists.",
    "work_email": "An employee with this work email already exists.",
}


@dataclass(frozen=True, slots=True)
class EmployeesDeps:
    db: Database
    auth: AuthDeps
    cipher: FieldCipher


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
    if body.sensitive is not None:
        errors.extend(_birth_date_errors(body.sensitive, body.date_of_joining, "sensitive."))
    if errors:
        raise ValidationError(*errors)


def _birth_date_errors(
    values: EmployeeSensitiveValues, joined: date, prefix: str = ""
) -> list[FieldError]:
    born = values.date_of_birth
    if born is None or born < joined:
        return []
    return [FieldError(f"{prefix}date_of_birth", "after_joining", BORN_AFTER_JOINING)]


def _plaintext(value: object) -> str:
    """The text that is encrypted: ISO dates, enum values, JSON for the emergency contact."""
    if isinstance(value, EmergencyContact):
        return value.model_dump_json()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _sent(values: EmployeeSensitiveValues) -> dict[SensitiveField, object]:
    """The fields the client sent, `null` included, in a fixed order."""
    return {
        field: getattr(values, field.value)
        for field in SensitiveField
        if field.value in values.model_fields_set
    }


def _encrypted_columns(
    cipher: FieldCipher,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    sent: dict[SensitiveField, object],
) -> dict[str, object]:
    """Column values for `employee_sensitive`: ciphertext bound to the column, employee
    and organisation, plus hints. `None` clears a field and its hint."""
    columns: dict[str, object] = {}
    for field, value in sent.items():
        encrypted, hint = repository.SENSITIVE_COLUMNS[field.value]
        plaintext = None if value is None else _plaintext(value)
        columns[encrypted] = (
            None
            if plaintext is None
            else cipher.encrypt(
                plaintext,
                FieldContext("employee_sensitive", encrypted, employee_id, organisation_id),
            )
        )
        if hint is not None:
            columns[hint] = None if plaintext is None else plaintext[-HINT_LENGTH:]
    return columns


def _changed(sent: dict[SensitiveField, object]) -> dict[str, object]:
    return {field.value: audit.CHANGED for field in sent}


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
    # Nulls on create set nothing, so only fields with a value are stored.
    sensitive = {
        field: value
        for field, value in (_sent(body.sensitive) if body.sensitive else {}).items()
        if value is not None
    }
    if sensitive:
        require(principal.roles, EMPLOYEES_SENSITIVE_MANAGE, Scope.ORG)
    organisation_id = principal.organisation_id
    values = body.model_dump(exclude={"invite", "sensitive"})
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
        if sensitive:
            await repository.upsert_sensitive(
                session,
                organisation_id,
                employee_id,
                _encrypted_columns(deps.cipher, organisation_id, employee_id, sensitive),
                actor=principal.user_id,
            )
        employee = Employee.model_validate(row)
        changes = audit.summarise_changes(
            {}, employee.model_dump(exclude={"id", "version", "created_at", "updated_at"})
        )
        await audit.record(
            session,
            actor=_actor(principal),
            action="employees.employee.create",
            entity_type="employee",
            entity_id=employee_id,
            changes={**changes, **_changed(sensitive)},
        )
    if body.invite:
        await email.nudge_sender(deps.auth.queue)
    return employee


def _summary(row: dict[str, object] | None) -> EmployeeSensitiveSummary:
    if row is None:
        return EmployeeSensitiveSummary(
            pan_hint=None, uan_hint=None, esi_hint=None, bank_account_hint=None, recorded=[]
        )
    return EmployeeSensitiveSummary.model_validate(
        {**row, "recorded": [field for field in SensitiveField if row[field.value]]}
    )


async def update_sensitive(
    deps: EmployeesDeps,
    principal: Principal,
    employee_id: uuid.UUID,
    body: EmployeeSensitiveValues,
) -> EmployeeSensitiveSummary:
    """Set or clear Restricted fields (FR-EMP-03, FR-EMP-06; API-23).

    Fields left out keep their value; `null` clears one with its hint. Returns
    hints and which fields have a value, never the values. Audited with each
    field sent recorded as "changed"; an empty body changes nothing and writes no
    entry. Another organisation's or an unknown employee is 404.
    """
    require(principal.roles, EMPLOYEES_SENSITIVE_MANAGE, Scope.ORG)
    organisation_id = principal.organisation_id
    sent = _sent(body)
    async with deps.db.transaction(principal.tenant_context) as session:
        joined = await repository.joining_date(session, organisation_id, employee_id)
        if joined is None:
            raise NotFound
        errors = _birth_date_errors(body, joined)
        if errors:
            raise ValidationError(*errors)
        if sent:
            await repository.upsert_sensitive(
                session,
                organisation_id,
                employee_id,
                _encrypted_columns(deps.cipher, organisation_id, employee_id, sent),
                actor=principal.user_id,
            )
            await audit.record(
                session,
                actor=_actor(principal),
                action="employees.sensitive.update",
                entity_type="employee",
                entity_id=employee_id,
                changes=_changed(sent),
            )
        return _summary(await repository.sensitive_summary(session, organisation_id, employee_id))


async def _decrypted(
    deps: EmployeesDeps,
    session: AsyncSession,
    organisation_id: uuid.UUID,
    employee_id: uuid.UUID,
    field: SensitiveField,
) -> str | None:
    """A Restricted field in plain text, or None if it has no value."""
    encrypted, _ = repository.SENSITIVE_COLUMNS[field.value]
    stored = await repository.sensitive_value(session, organisation_id, employee_id, encrypted)
    if stored is None:
        return None
    context = FieldContext("employee_sensitive", encrypted, employee_id, organisation_id)
    return deps.cipher.decrypt(stored, context)


async def reveal_sensitive(
    deps: EmployeesDeps, principal: Principal, employee_id: uuid.UUID, field: SensitiveField
) -> RevealedValue:
    """One Restricted field in plain text (FR-EMP-06, NFR-SEC-05; API §5.2, API-26).

    HR Managers may reveal any employee's field, an employee only their own.
    Each reveal is rate-limited per user (API §8) and audited with the field's
    name, never its value. An empty field is 404 and is not audited; another
    organisation's or an unknown employee is 404.
    """
    require(principal.roles, EMPLOYEES_SENSITIVE_REVEAL, Scope.OWN)
    organisation_id = principal.organisation_id
    async with deps.db.transaction(principal.tenant_context) as session:
        row = await repository.employee(session, organisation_id, employee_id)
        if row is None:
            raise NotFound
        if row["user_id"] != principal.user_id:
            require(principal.roles, EMPLOYEES_SENSITIVE_REVEAL, Scope.ORG)
        # Counted before the value is read, so probing empty fields also uses the limit.
        await ratelimit.hit(deps.auth.redis, ratelimit.REVEAL_PER_USER, str(principal.user_id))
        plaintext = await _decrypted(deps, session, organisation_id, employee_id, field)
        if plaintext is None:
            raise NotFound(NOT_RECORDED)
        await audit.record(
            session,
            actor=_actor(principal),
            action="employees.sensitive.reveal",
            entity_type="employee",
            entity_id=employee_id,
            changes={"field": field.value},
        )
    value: str | EmergencyContact = (
        EmergencyContact.model_validate_json(plaintext)
        if field is SensitiveField.EMERGENCY_CONTACT
        else plaintext
    )
    return RevealedValue(field=field, value=value)


def _changed_values(current: Employee, body: UpdateEmployeeRequest) -> dict[str, object]:
    """The fields sent whose value differs from the stored one."""
    sent = body.model_dump(include=body.model_fields_set & repository.UPDATABLE_COLUMNS)
    return {field: value for field, value in sent.items() if getattr(current, field) != value}


async def _job_change_errors(
    session: AsyncSession,
    principal: Principal,
    current: Employee,
    body: UpdateEmployeeRequest,
    *,
    job_changed: bool,
    now: datetime,
) -> list[FieldError]:
    """`change_reason` and `effective_from` come with a job change and only then. The
    date is not before the latest history entry, nor after today in the organisation's
    timezone (or the joining date, if later)."""
    given = {"change_reason": body.change_reason, "effective_from": body.effective_from}
    if not job_changed:
        return [
            FieldError(field, "no_job_change", NO_JOB_CHANGE)
            for field, value in given.items()
            if value is not None
        ]
    errors = [
        FieldError(field, "required", JOB_CHANGE_DETAIL[field])
        for field, value in given.items()
        if value is None
    ]
    effective = body.effective_from
    if effective is None:
        return errors
    latest = await repository.latest_job_change(session, principal.organisation_id, current.id)
    today = await organisation_service.local_date(session, now)
    if latest is not None and effective < latest:
        errors.append(FieldError("effective_from", "before_latest_change", BEFORE_LATEST_CHANGE))
    elif effective > max(today, current.date_of_joining):
        errors.append(FieldError("effective_from", "in_future", EFFECTIVE_IN_FUTURE))
    return errors


async def _update_errors(
    session: AsyncSession,
    principal: Principal,
    current: Employee,
    body: UpdateEmployeeRequest,
    changed: dict[str, object],
    *,
    now: datetime,
) -> list[FieldError]:
    organisation_id = principal.organisation_id
    after = current.model_copy(update=changed)
    errors = [
        FieldError(field, "not_found", STRUCTURE_UNAVAILABLE[field])
        for field in await organisation_service.inactive_structure(
            session,
            organisation_id,
            department_id=after.department_id,
            designation_id=after.designation_id,
            location_id=after.location_id,
        )
        if field in changed  # a structure row deleted since stays until it is changed
    ]
    manager = after.manager_id
    if "manager_id" in changed and manager is not None:
        # FR-EMP-05: not themselves, nor anyone below them in the reporting line.
        status = await repository.manager_status(session, organisation_id, manager)
        if manager == current.id:
            errors.append(FieldError("manager_id", "own_manager", OWN_MANAGER))
        elif status is None or status == EmployeeStatus.EXITED:
            errors.append(FieldError("manager_id", "not_found", MANAGER_UNAVAILABLE))
        elif await repository.reports_to(session, organisation_id, manager, current.id):
            errors.append(FieldError("manager_id", "cycle", MANAGER_CYCLE))
    probation = after.probation_end_date
    if "probation_end_date" in changed and probation and probation < after.date_of_joining:
        errors.append(FieldError("probation_end_date", "before_joining", PROBATION_BEFORE_JOINING))
    job_changed = not JOB_FIELDS.isdisjoint(changed)
    errors.extend(
        await _job_change_errors(
            session, principal, current, body, job_changed=job_changed, now=now
        )
    )
    return errors


async def _emergency_contact(
    deps: EmployeesDeps, session: AsyncSession, organisation_id: uuid.UUID, employee_id: uuid.UUID
) -> EmergencyContact | None:
    stored = await _decrypted(
        deps, session, organisation_id, employee_id, SensitiveField.EMERGENCY_CONTACT
    )
    return None if stored is None else EmergencyContact.model_validate_json(stored)


async def update_employee(
    deps: EmployeesDeps,
    principal: Principal,
    employee_id: uuid.UUID,
    body: UpdateEmployeeRequest,
    *,
    now: datetime,
) -> EmployeeView:
    """Change personal and job fields (FR-EMP-03, FR-EMP-05, FR-EMP-07; API §5.2,
    API-27, API-28).

    HR may change any listed field; an employee only their own `phone` and
    `emergency_contact` (other fields, or another employee, are 403). The emergency
    contact is stored encrypted and audited as "changed". The response is the view
    `GET /employees/{id}` gives the caller. A stale `version` or an exited employee
    is 409. A change to a job field
    appends a job history entry with `change_reason`, effective on
    `effective_from`, which is not before the latest entry and not after today
    in the organisation's timezone (or the joining date, if later). A manager
    who is the employee or reports to them is 422 `own_manager` or `cycle`.
    Audited with old and new values. Sending only current values changes nothing.
    """
    hr = has_permission(principal.roles, EMPLOYEES_EMPLOYEE_UPDATE, Scope.ORG)
    if not hr:
        require(principal.roles, EMPLOYEES_CONTACT_UPDATE, Scope.OWN)
    organisation_id = principal.organisation_id
    async with deps.db.transaction(principal.tenant_context) as session:
        row = await repository.employee(session, organisation_id, employee_id)
        if row is None:
            raise NotFound
        if not hr and (
            row["user_id"] != principal.user_id or not body.model_fields_set <= SELF_SERVICE_FIELDS
        ):
            raise Forbidden(HR_ONLY_FIELDS)
        if row["version"] != body.version:
            raise Conflict(STALE_EMPLOYEE)
        if row["status"] == EmployeeStatus.EXITED:
            raise Conflict(EXITED_UNCHANGEABLE)
        current = Employee.model_validate(row)
        changed = _changed_values(current, body)
        errors = await _update_errors(session, principal, current, body, changed, now=now)
        if errors:
            raise ValidationError(*errors)
        contact_changed = "emergency_contact" in body.model_fields_set and (
            body.emergency_contact
            != await _emergency_contact(deps, session, organisation_id, employee_id)
        )
        if not changed and not contact_changed:
            return await _view(session, principal, row)  # API §2.4: nothing to change
        updated = await repository.update_employee(
            session,
            organisation_id,
            employee_id,
            changed,
            version=body.version,
            actor=principal.user_id,
        )
        if updated is None:
            raise Conflict(STALE_EMPLOYEE)
        audit_changes = audit.summarise_changes(
            {field: getattr(current, field) for field in changed}, changed
        )
        if contact_changed:
            contact: dict[SensitiveField, object] = {
                SensitiveField.EMERGENCY_CONTACT: body.emergency_contact
            }
            await repository.upsert_sensitive(
                session,
                organisation_id,
                employee_id,
                _encrypted_columns(deps.cipher, organisation_id, employee_id, contact),
                actor=principal.user_id,
            )
            audit_changes.update(_changed(contact))
        if body.change_reason is not None and body.effective_from is not None:
            await repository.insert_job_history(
                session,
                organisation_id,
                updated,
                effective_from=body.effective_from,
                change_reason=body.change_reason.value,
                actor=principal.user_id,
            )
            audit_changes["job_change"] = {
                "change_reason": body.change_reason.value,
                "effective_from": body.effective_from.isoformat(),
            }
        await audit.record(
            session,
            actor=_actor(principal),
            action="employees.employee.update",
            entity_type="employee",
            entity_id=employee_id,
            changes=audit_changes,
        )
        return await _view(session, principal, updated)


# FR-EMP-04: onboarding -> active -> notice -> exited, plus an exit without notice
# and a withdrawn resignation (API-29).
TRANSITIONS: dict[EmployeeStatus, frozenset[EmployeeStatus]] = {
    EmployeeStatus.ONBOARDING: frozenset({EmployeeStatus.ACTIVE}),
    EmployeeStatus.ACTIVE: frozenset({EmployeeStatus.NOTICE, EmployeeStatus.EXITED}),
    EmployeeStatus.NOTICE: frozenset({EmployeeStatus.ACTIVE, EmployeeStatus.EXITED}),
    EmployeeStatus.EXITED: frozenset(),
}
INVALID_TRANSITION = "An employee cannot move from {old} to {new}."
OWN_EXIT = "You cannot exit your own employee record."
EXIT_DETAIL = {
    "exit_date": "Enter the last working day.",
    "exit_reason": "Enter why the employee is leaving.",
}
NOT_FOR_ACTIVE = "Leave this out when making an employee active."
ACTIVE_BEFORE_JOINING = "An employee can be made active from their joining date."
EXIT_BEFORE_JOINING = "The last working day cannot be before the joining date."
EXIT_IN_PAST = "The planned last working day cannot be in the past."
EXIT_IN_FUTURE = "An employee can exit on or after their last working day."


def _exit_errors(
    current: Employee,
    new: EmployeeStatus,
    exit_date: date | None,
    exit_reason: str | None,
    today: date,
) -> list[FieldError]:
    """Exit fields for a transition: none for `active`; a last working day and a reason
    for `notice` (from today) and `exited` (up to today), never before joining."""
    if new is EmployeeStatus.ACTIVE:
        errors = [
            FieldError(field, "not_allowed", NOT_FOR_ACTIVE)
            for field, value in (("exit_date", exit_date), ("exit_reason", exit_reason))
            if value is not None
        ]
        if current.status is EmployeeStatus.ONBOARDING and current.date_of_joining > today:
            errors.append(FieldError("status", "before_joining", ACTIVE_BEFORE_JOINING))
        return errors
    errors = [
        FieldError(field, "required", EXIT_DETAIL[field])
        for field, value in (("exit_date", exit_date), ("exit_reason", exit_reason))
        if value is None
    ]
    if exit_date is None:
        return errors
    if exit_date < current.date_of_joining:
        errors.append(FieldError("exit_date", "before_joining", EXIT_BEFORE_JOINING))
    elif new is EmployeeStatus.NOTICE and exit_date < today:
        errors.append(FieldError("exit_date", "in_past", EXIT_IN_PAST))
    elif new is EmployeeStatus.EXITED and exit_date > today:
        errors.append(FieldError("exit_date", "in_future", EXIT_IN_FUTURE))
    return errors


async def change_status(
    deps: EmployeesDeps,
    principal: Principal,
    employee_id: uuid.UUID,
    body: StatusChangeRequest,
    *,
    now: datetime,
) -> EmployeeView:
    """Move an employee through their lifecycle (FR-EMP-04, H1; API §5.2, API-29).

    Allowed: onboarding -> active, active -> notice or exited, notice -> active
    (exit fields cleared) or exited; anything else is 409. Notice and exit need a
    last working day and a reason; from notice, the planned ones are kept if left
    out. Exiting deactivates the employee's login in the same transaction, and their
    sessions end at once. Asking for the current status changes nothing (API §2.4).
    Audited, with the exit reason recorded as "changed".
    """
    require(principal.roles, EMPLOYEES_STATUS_CHANGE, Scope.ORG)
    organisation_id = principal.organisation_id
    new = EmployeeStatus(body.status)
    async with deps.db.transaction(principal.tenant_context) as session:
        row = await repository.employee(session, organisation_id, employee_id)
        if row is None:
            raise NotFound
        current = Employee.model_validate(row)
        if current.status is new:
            return await _view(session, principal, row)
        if current.version != body.version:
            raise Conflict(STALE_EMPLOYEE)
        if new not in TRANSITIONS[current.status]:
            raise Conflict(INVALID_TRANSITION.format(old=current.status, new=new))
        if new is EmployeeStatus.EXITED and current.user_id == principal.user_id:
            raise Conflict(OWN_EXIT)
        keep = current.status is EmployeeStatus.NOTICE and new is EmployeeStatus.EXITED
        exit_date = body.exit_date or (current.exit_date if keep else None)
        exit_reason = body.exit_reason or (current.exit_reason if keep else None)
        today = await organisation_service.local_date(session, now)
        errors = _exit_errors(current, new, exit_date, exit_reason, today)
        if errors:
            raise ValidationError(*errors)
        updated = await repository.set_status(
            session,
            organisation_id,
            employee_id,
            status=new.value,
            exit_date=exit_date,
            exit_reason=exit_reason,
            version=body.version,
            actor=principal.user_id,
        )
        if updated is None:
            raise Conflict(STALE_EMPLOYEE)
        fields = ("status", "exit_date", "exit_reason")
        await audit.record(
            session,
            actor=_actor(principal),
            action="employees.employee.status_change",
            entity_type="employee",
            entity_id=employee_id,
            changes=audit.summarise_changes(
                {field: row[field] for field in fields},
                {field: updated[field] for field in fields},
                sensitive=("exit_reason",),
            ),
        )
        login = current.user_id if new is EmployeeStatus.EXITED else None
        ended = login is not None and await auth_service.deactivate_in_transaction(
            session, login, actor=_actor(principal)
        )
        view = await _view(session, principal, updated)
    if ended and login is not None:
        await evict_principal(deps.auth.redis, TenantContext(organisation_id, login))
    return view


async def list_job_history(
    deps: EmployeesDeps,
    principal: Principal,
    employee_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
) -> Page[JobHistoryEntry]:
    """An employee's job history, newest first (FR-EMP-04; API §5.2, API-30).

    HR Managers and Org Admins read any employee's; managers only those below them
    in the reporting line (not their own). Others are 403; another organisation's
    or an unknown employee is 404. Reading is not audited.
    """
    roles, organisation_id = principal.roles, principal.organisation_id
    org_wide = has_permission(roles, EMPLOYEES_JOB_HISTORY_READ, Scope.ORG)
    if not org_wide:
        require(roles, EMPLOYEES_JOB_HISTORY_READ, Scope.TEAM)
    async with deps.db.transaction(principal.tenant_context) as session:
        if await repository.employee(session, organisation_id, employee_id) is None:
            raise NotFound
        if not org_wide and not await _in_team(session, principal, employee_id):
            raise Forbidden
        rows, total = await repository.job_history(
            session,
            organisation_id,
            employee_id,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
    return Page(
        items=[JobHistoryEntry.model_validate(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


# No list is unbounded (AGENTS §7.3); an org chart is not paged, so it is capped.
ORG_CHART_LIMIT = 2000


async def org_chart(
    deps: EmployeesDeps, principal: Principal, root_id: uuid.UUID | None
) -> OrgChart:
    """The org chart from reporting lines (FR-EMP-09; API §5.2, API-31).

    Every role sees active and notice employees with their name, designation and
    manager, as a flat list the client arranges into a tree. With `root_id`, only
    that employee and those below them; an unknown, inactive or other
    organisation's root is 404. At most `ORG_CHART_LIMIT` nodes, with `truncated`.
    """
    require(principal.roles, EMPLOYEES_DIRECTORY_READ, Scope.ORG)
    organisation_id = principal.organisation_id
    async with deps.db.transaction(principal.tenant_context) as session:
        rows = await repository.org_chart(
            session, organisation_id, root_id, limit=ORG_CHART_LIMIT + 1
        )
        if root_id is not None and not rows:
            raise NotFound
        kept = rows[:ORG_CHART_LIMIT]
        designations = sorted({uuid.UUID(str(row["designation_id"])) for row in kept})
        titles = await organisation_service.designation_titles(
            session, organisation_id, designations
        )
    nodes = [
        OrgChartNode(
            id=uuid.UUID(str(row["id"])),
            name=" ".join(str(part) for part in (row["first_name"], row["last_name"]) if part),
            designation=titles[uuid.UUID(str(row["designation_id"]))],
            manager_id=None if row["manager_id"] is None else uuid.UUID(str(row["manager_id"])),
        )
        for row in kept
    ]
    return OrgChart(items=nodes, truncated=len(rows) > ORG_CHART_LIMIT)


INACTIVE_STATUSES = frozenset({EmployeeStatus.ONBOARDING, EmployeeStatus.EXITED})


async def _in_team(session: AsyncSession, principal: Principal, employee_id: uuid.UUID) -> bool:
    """Whether the employee is in the caller's reporting tree (below them)."""
    viewer = await repository.employee_id_for_user(
        session, principal.organisation_id, principal.user_id
    )
    return viewer is not None and await repository.reports_to(
        session, principal.organisation_id, employee_id, viewer
    )


async def get_employee(
    deps: EmployeesDeps, principal: Principal, employee_id: uuid.UUID
) -> EmployeeView:
    """An employee's profile, shaped by who asks (FR-EMP-06; API §2, API-24).

    HR Managers get every field with Restricted field hints; the employee gets
    their own profile with their hints; Org Admins, and managers for their
    reporting tree, get job and personal fields; everyone else gets the directory
    fields. The Employee role sees onboarding and exited employees only as
    themselves: otherwise they are 404, like another organisation's ID.
    """
    require(principal.roles, EMPLOYEES_DIRECTORY_READ, Scope.ORG)
    async with deps.db.transaction(principal.tenant_context) as session:
        row = await repository.employee(session, principal.organisation_id, employee_id)
        if row is None:
            raise NotFound
        return await _view(session, principal, row)


async def _view(
    session: AsyncSession, principal: Principal, row: dict[str, object]
) -> EmployeeView:
    """The employee as the caller may see them (API-24)."""
    roles, organisation_id = principal.roles, principal.organisation_id
    employee_id = uuid.UUID(str(row["id"]))

    async def sensitive() -> EmployeeSensitiveSummary:
        return _summary(await repository.sensitive_summary(session, organisation_id, employee_id))

    if has_permission(roles, EMPLOYEES_EMPLOYEE_READ, Scope.ORG) and has_permission(
        roles, EMPLOYEES_SENSITIVE_READ, Scope.ORG
    ):
        return EmployeeHRView.model_validate({**row, "sensitive": await sensitive()})
    own = row["user_id"] == principal.user_id
    if own and has_permission(roles, EMPLOYEES_EMPLOYEE_READ, Scope.OWN):
        if has_permission(roles, EMPLOYEES_SENSITIVE_READ, Scope.OWN):
            return EmployeeSelfView.model_validate({**row, "sensitive": await sensitive()})
        return EmployeeProfileView.model_validate(row)
    if has_permission(roles, EMPLOYEES_EMPLOYEE_READ, Scope.ORG) or (
        has_permission(roles, EMPLOYEES_EMPLOYEE_READ, Scope.TEAM)
        and await _in_team(session, principal, employee_id)
    ):
        return EmployeeProfileView.model_validate(row)
    if row["status"] in INACTIVE_STATUSES and not has_permission(
        roles, EMPLOYEES_DIRECTORY_READ_INACTIVE, Scope.ORG
    ):
        raise NotFound
    return EmployeeDirectoryView.model_validate(row)


@dataclass(frozen=True, slots=True)
class DirectoryQuery:
    """Directory filters (API §2.6): each list matches any of its values; empty is no filter."""

    search: str | None = None
    department_ids: list[uuid.UUID] = dataclass_field(default_factory=list)
    designation_ids: list[uuid.UUID] = dataclass_field(default_factory=list)
    location_ids: list[uuid.UUID] = dataclass_field(default_factory=list)
    manager_ids: list[uuid.UUID] = dataclass_field(default_factory=list)
    statuses: list[EmployeeStatus] = dataclass_field(default_factory=list)


ACTIVE_STATUSES = [EmployeeStatus.ACTIVE, EmployeeStatus.NOTICE]


def _visible_statuses(principal: Principal, wanted: list[EmployeeStatus]) -> list[str] | None:
    """The statuses to match (empty: any). Without `read_inactive` (the Employee role)
    only active and notice employees are listed, whatever was asked for (API §5.2);
    None when nothing asked for is visible."""
    if has_permission(principal.roles, EMPLOYEES_DIRECTORY_READ_INACTIVE, Scope.ORG):
        return [status.value for status in wanted]
    allowed = [status.value for status in ACTIVE_STATUSES if not wanted or status in wanted]
    return allowed or None


async def list_directory(
    deps: EmployeesDeps,
    principal: Principal,
    query: DirectoryQuery,
    *,
    sort: EmployeeSort,
    page: int,
    page_size: int,
) -> Page[EmployeeDirectoryItem]:
    """The employee directory (FR-EMP-08; API-25): directory fields only, for every
    role. `search` matches the full name, code or work email, ignoring case."""
    require(principal.roles, EMPLOYEES_DIRECTORY_READ, Scope.ORG)
    statuses = _visible_statuses(principal, query.statuses)
    if statuses is None:
        return Page(items=[], page=page, page_size=page_size, total=0)
    filters: dict[str, list[object]] = {
        "department_ids": list(query.department_ids),
        "designation_ids": list(query.designation_ids),
        "location_ids": list(query.location_ids),
        "manager_ids": list(query.manager_ids),
        "statuses": list(statuses),
    }
    async with deps.db.transaction(principal.tenant_context) as session:
        rows, total = await repository.list_directory(
            session,
            principal.organisation_id,
            search=query.search,
            filters=filters,
            sort=sort.value,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
    items = [EmployeeDirectoryItem.model_validate(row) for row in rows]
    return Page(items=items, page=page, page_size=page_size, total=total)
