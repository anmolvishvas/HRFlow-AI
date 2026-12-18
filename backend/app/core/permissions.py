"""Permission registry and checks (ARCHITECTURE §7.2, API §3.3, PRD §14).

- Permissions are `<module>.<resource>.<action>` strings, each with the scopes it
  may be granted at.
- Roles map to permissions at specific scopes, following the PRD §14 matrix. A
  user's permissions are the union over their roles.
- Rows of the matrix are added with the module that builds the matching endpoints.
  Phase 3 registers the auth and platform rows; other modules add theirs.
- The server checks permissions in services with `require`. The frontend's copy
  (from `/me`) is for display only.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.core.errors import Forbidden


class Scope(StrEnum):
    OWN = "own"
    TEAM = "team"
    ORG = "org"
    PLATFORM = "platform"


class Role(StrEnum):
    """Tenant roles match `user_roles.role` (DATABASE §5.1). Super Admin is not stored
    as a role: it is derived from `users.is_platform_admin`."""

    SUPER_ADMIN = "super_admin"
    ORG_ADMIN = "org_admin"
    HR_MANAGER = "hr_manager"
    RECRUITER = "recruiter"
    MANAGER = "manager"
    EMPLOYEE = "employee"


TENANT_ROLES: frozenset[Role] = frozenset(Role) - {Role.SUPER_ADMIN}


@dataclass(frozen=True, slots=True)
class Permission:
    key: str
    scopes: frozenset[Scope]


def _permission(key: str, *scopes: Scope) -> Permission:
    return Permission(key, frozenset(scopes))


# PRD §14: "Manage tenants".
PLATFORM_TENANT_MANAGE = _permission("platform.tenant.manage", Scope.PLATFORM)
# PRD §14: "Users and role assignment" (OA full, HR read); API §5.1.
AUTH_USER_READ = _permission("auth.user.read", Scope.ORG)
AUTH_USER_MANAGE = _permission("auth.user.manage", Scope.ORG)
# API §5.1: resending an invite is open to OA and HR (HR invites employees).
AUTH_INVITE_RESEND = _permission("auth.invite.resend", Scope.ORG)
# PRD §14 "Organisation settings" (OA full, HR read); API §5.2, FR-ADM-01.
ORGANISATION_SETTINGS_READ = _permission("organisation.settings.read", Scope.ORG)
ORGANISATION_SETTINGS_MANAGE = _permission("organisation.settings.manage", Scope.ORG)
# PRD §14 "Departments, designations, locations" (OA and HR full, others read); API §5.2.
ORGANISATION_STRUCTURE_READ = _permission("organisation.structure.read", Scope.ORG)
ORGANISATION_STRUCTURE_MANAGE = _permission("organisation.structure.manage", Scope.ORG)
# PRD §14 "Create, exit employee" (HR only, H1); API §5.2, FR-EMP-03.
EMPLOYEES_EMPLOYEE_CREATE = _permission("employees.employee.create", Scope.ORG)
# PRD §14 "Employee record: job and personal" (HR full); API §5.2, FR-EMP-05.
EMPLOYEES_EMPLOYEE_UPDATE = _permission("employees.employee.update", Scope.ORG)
# PRD §14 "Create, exit employee" (HR only, H1); FR-EMP-04 lifecycle transitions.
EMPLOYEES_STATUS_CHANGE = _permission("employees.status.change", Scope.ORG)
# API §5.2 job history: HR and OA (org), managers for their reporting tree (team).
EMPLOYEES_JOB_HISTORY_READ = _permission("employees.job_history.read", Scope.ORG, Scope.TEAM)
# FR-EMP-07: an employee changes their own phone and emergency contact directly (API-28).
EMPLOYEES_CONTACT_UPDATE = _permission("employees.contact.update", Scope.OWN)
# PRD §14 "Employee directory (non-sensitive)": every role. The Employee role sees only
# active and notice employees (API §5.2); `read_inactive` adds onboarding and exited.
EMPLOYEES_DIRECTORY_READ = _permission("employees.directory.read", Scope.ORG)
EMPLOYEES_DIRECTORY_READ_INACTIVE = _permission("employees.directory.read_inactive", Scope.ORG)
# PRD §14 "Employee record: job and personal" (OA and HR org, manager team, employee own).
EMPLOYEES_EMPLOYEE_READ = _permission("employees.employee.read", Scope.ORG, Scope.TEAM, Scope.OWN)
# PRD §14 "Employee record: sensitive": hints for HR, and the employee's own (D-11: not OA).
EMPLOYEES_SENSITIVE_READ = _permission("employees.sensitive.read", Scope.ORG, Scope.OWN)
# API §5.2 reveal: one Restricted value in plain text, HR any employee, the employee
# their own (D-11: not OA); audited and rate-limited (DESIGN §8.2).
EMPLOYEES_SENSITIVE_REVEAL = _permission("employees.sensitive.reveal", Scope.ORG, Scope.OWN)
# PRD §14 "Employee record: sensitive" (HR full; the employee's own read comes later).
EMPLOYEES_SENSITIVE_MANAGE = _permission("employees.sensitive.manage", Scope.ORG)
# API §12: a job's status is visible to the user who enqueued it, OA and HR.
JOBS_JOB_READ = _permission("jobs.job.read", Scope.OWN, Scope.ORG)

PERMISSIONS: Mapping[str, Permission] = {
    p.key: p
    for p in (
        PLATFORM_TENANT_MANAGE,
        AUTH_USER_READ,
        AUTH_USER_MANAGE,
        AUTH_INVITE_RESEND,
        ORGANISATION_SETTINGS_READ,
        ORGANISATION_SETTINGS_MANAGE,
        ORGANISATION_STRUCTURE_READ,
        ORGANISATION_STRUCTURE_MANAGE,
        EMPLOYEES_DIRECTORY_READ,
        EMPLOYEES_DIRECTORY_READ_INACTIVE,
        EMPLOYEES_EMPLOYEE_READ,
        EMPLOYEES_EMPLOYEE_CREATE,
        EMPLOYEES_EMPLOYEE_UPDATE,
        EMPLOYEES_STATUS_CHANGE,
        EMPLOYEES_JOB_HISTORY_READ,
        EMPLOYEES_CONTACT_UPDATE,
        EMPLOYEES_SENSITIVE_READ,
        EMPLOYEES_SENSITIVE_REVEAL,
        EMPLOYEES_SENSITIVE_MANAGE,
        JOBS_JOB_READ,
    )
}

_OWN = frozenset({Scope.OWN})
_ORG = frozenset({Scope.ORG})

ROLE_GRANTS: Mapping[Role, Mapping[Permission, frozenset[Scope]]] = {
    Role.SUPER_ADMIN: {PLATFORM_TENANT_MANAGE: frozenset({Scope.PLATFORM})},
    Role.ORG_ADMIN: {
        AUTH_USER_READ: _ORG,
        AUTH_USER_MANAGE: _ORG,
        AUTH_INVITE_RESEND: _ORG,
        ORGANISATION_SETTINGS_READ: _ORG,
        ORGANISATION_SETTINGS_MANAGE: _ORG,
        ORGANISATION_STRUCTURE_READ: _ORG,
        ORGANISATION_STRUCTURE_MANAGE: _ORG,
        EMPLOYEES_DIRECTORY_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ_INACTIVE: _ORG,
        EMPLOYEES_EMPLOYEE_READ: _ORG,
        EMPLOYEES_JOB_HISTORY_READ: _ORG,
        JOBS_JOB_READ: _ORG,
    },
    Role.HR_MANAGER: {
        AUTH_USER_READ: _ORG,
        AUTH_INVITE_RESEND: _ORG,
        ORGANISATION_SETTINGS_READ: _ORG,
        ORGANISATION_STRUCTURE_READ: _ORG,
        ORGANISATION_STRUCTURE_MANAGE: _ORG,
        EMPLOYEES_DIRECTORY_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ_INACTIVE: _ORG,
        EMPLOYEES_EMPLOYEE_READ: _ORG,
        EMPLOYEES_EMPLOYEE_CREATE: _ORG,
        EMPLOYEES_EMPLOYEE_UPDATE: _ORG,
        EMPLOYEES_STATUS_CHANGE: _ORG,
        EMPLOYEES_JOB_HISTORY_READ: _ORG,
        EMPLOYEES_SENSITIVE_READ: _ORG,
        EMPLOYEES_SENSITIVE_REVEAL: _ORG,
        EMPLOYEES_SENSITIVE_MANAGE: _ORG,
        JOBS_JOB_READ: _ORG,
    },
    Role.RECRUITER: {
        ORGANISATION_STRUCTURE_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ_INACTIVE: _ORG,
        JOBS_JOB_READ: _OWN,
    },
    Role.MANAGER: {
        ORGANISATION_STRUCTURE_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ_INACTIVE: _ORG,
        EMPLOYEES_EMPLOYEE_READ: frozenset({Scope.TEAM}),
        EMPLOYEES_JOB_HISTORY_READ: frozenset({Scope.TEAM}),
        JOBS_JOB_READ: _OWN,
    },
    Role.EMPLOYEE: {
        ORGANISATION_STRUCTURE_READ: _ORG,
        EMPLOYEES_DIRECTORY_READ: _ORG,
        EMPLOYEES_EMPLOYEE_READ: _OWN,
        EMPLOYEES_SENSITIVE_READ: _OWN,
        EMPLOYEES_SENSITIVE_REVEAL: _OWN,
        EMPLOYEES_CONTACT_UPDATE: _OWN,
        JOBS_JOB_READ: _OWN,
    },
}


def effective_permissions(roles: Iterable[Role]) -> dict[str, frozenset[Scope]]:
    """Union of the roles' grants: permission key -> scopes (for checks and `/me`)."""
    result: dict[str, frozenset[Scope]] = {}
    for role in roles:
        for permission, scopes in ROLE_GRANTS[role].items():
            result[permission.key] = result.get(permission.key, frozenset()) | scopes
    return result


def scope_covers(granted: Scope, needed: Scope) -> bool:
    """Whether a grant at `granted` scope allows an action needing `needed` scope.

    Organisation scope includes a user's team and their own records. Team scope does
    not include "own": a manager's own records need an explicit own-scope grant.
    """
    if granted is needed:
        return True
    return granted is Scope.ORG and needed in (Scope.TEAM, Scope.OWN)


def has_permission(roles: Iterable[Role], permission: Permission, scope: Scope) -> bool:
    granted = effective_permissions(roles).get(permission.key, frozenset())
    return any(scope_covers(g, scope) for g in granted)


def require(roles: Iterable[Role], permission: Permission, scope: Scope) -> None:
    """Raise `Forbidden` unless the roles grant `permission` at `scope` (API §3.2 step 6).

    The caller decides `scope` from the target: `own` for the user's own records,
    `team` for their reporting tree, `org` otherwise. Whether a target is in the
    team is resolved by the calling service.
    """
    if scope not in permission.scopes:
        raise ValueError(f"{permission.key} is never granted at scope {scope}")
    if not has_permission(roles, permission, scope):
        raise Forbidden
