"""Permission registry and checks (ARCHITECTURE §7.2, PRD §14)."""

import re

import pytest

from app.core.errors import Forbidden
from app.core.permissions import (
    AUTH_INVITE_RESEND,
    AUTH_USER_MANAGE,
    AUTH_USER_READ,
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
    JOBS_JOB_READ,
    ORGANISATION_SETTINGS_MANAGE,
    ORGANISATION_SETTINGS_READ,
    ORGANISATION_STRUCTURE_MANAGE,
    ORGANISATION_STRUCTURE_READ,
    PERMISSIONS,
    PLATFORM_TENANT_MANAGE,
    ROLE_GRANTS,
    TENANT_ROLES,
    Permission,
    Role,
    Scope,
    effective_permissions,
    has_permission,
    require,
    scope_covers,
)

NAME = re.compile(r"^[a-z_]+\.[a-z_]+\.[a-z_]+$")


def test_permission_names_follow_the_convention() -> None:
    for key, permission in PERMISSIONS.items():
        assert NAME.fullmatch(key), key
        assert permission.key == key
        assert permission.scopes, key


def test_every_role_has_an_entry_and_grants_only_registered_scopes() -> None:
    assert set(ROLE_GRANTS) == set(Role)
    for role, grants in ROLE_GRANTS.items():
        for permission, scopes in grants.items():
            assert PERMISSIONS[permission.key] is permission, (role, permission.key)
            assert scopes, (role, permission.key)
            assert scopes <= permission.scopes, (role, permission.key)


def test_every_registered_permission_is_granted_to_some_role() -> None:
    granted = {p.key for grants in ROLE_GRANTS.values() for p in grants}
    assert granted == set(PERMISSIONS)


def test_platform_scope_is_super_admin_only() -> None:
    # PRD §4: Super Admin manages tenants; tenant roles never act at platform scope.
    for role in TENANT_ROLES:
        assert all(Scope.PLATFORM not in s for s in effective_permissions([role]).values())
    assert effective_permissions([Role.SUPER_ADMIN]) == {
        PLATFORM_TENANT_MANAGE.key: frozenset({Scope.PLATFORM})
    }


OWN, TEAM, ORG = Scope.OWN, Scope.TEAM, Scope.ORG
DIRECTORY = {(EMPLOYEES_DIRECTORY_READ, ORG), (EMPLOYEES_DIRECTORY_READ_INACTIVE, ORG)}
RECORD_ALL = {(EMPLOYEES_EMPLOYEE_READ, scope) for scope in (ORG, TEAM, OWN)}
HISTORY_ALL = {(EMPLOYEES_JOB_HISTORY_READ, ORG), (EMPLOYEES_JOB_HISTORY_READ, TEAM)}


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        # PRD §14 "Users and role assignment": OA full, HR read, others none.
        # API §5.1: resend invite is OA and HR.
        # API §12: job status for the user who enqueued it (own), OA and HR (org).
        # PRD §14 "Organisation settings": OA full, HR read, others none.
        # PRD §14 "Departments, designations, locations": OA and HR full, others read.
        # PRD §14 employees: directory for all (Employee role: active and notice only);
        # job and personal records OA and HR (org), manager (team), employee (own);
        # sensitive HR (org) and employee (own); create HR.
        (
            Role.ORG_ADMIN,
            {
                (AUTH_USER_READ, ORG),
                (AUTH_USER_MANAGE, ORG),
                (AUTH_INVITE_RESEND, ORG),
                (ORGANISATION_SETTINGS_READ, ORG),
                (ORGANISATION_SETTINGS_MANAGE, ORG),
                (ORGANISATION_STRUCTURE_READ, ORG),
                (ORGANISATION_STRUCTURE_MANAGE, ORG),
                (JOBS_JOB_READ, ORG),
                (JOBS_JOB_READ, OWN),
                *DIRECTORY,
                *RECORD_ALL,
                *HISTORY_ALL,
            },
        ),
        (
            Role.HR_MANAGER,
            {
                (AUTH_USER_READ, ORG),
                (AUTH_INVITE_RESEND, ORG),
                (ORGANISATION_SETTINGS_READ, ORG),
                (ORGANISATION_STRUCTURE_READ, ORG),
                (ORGANISATION_STRUCTURE_MANAGE, ORG),
                (EMPLOYEES_EMPLOYEE_CREATE, ORG),
                (EMPLOYEES_EMPLOYEE_UPDATE, ORG),
                (EMPLOYEES_STATUS_CHANGE, ORG),
                (EMPLOYEES_SENSITIVE_MANAGE, ORG),
                (EMPLOYEES_SENSITIVE_READ, ORG),
                (EMPLOYEES_SENSITIVE_READ, OWN),
                (EMPLOYEES_SENSITIVE_REVEAL, ORG),
                (EMPLOYEES_SENSITIVE_REVEAL, OWN),
                (JOBS_JOB_READ, ORG),
                (JOBS_JOB_READ, OWN),
                *DIRECTORY,
                *RECORD_ALL,
                *HISTORY_ALL,
            },
        ),
        (Role.RECRUITER, {(ORGANISATION_STRUCTURE_READ, ORG), (JOBS_JOB_READ, OWN), *DIRECTORY}),
        (
            Role.MANAGER,
            {
                (ORGANISATION_STRUCTURE_READ, ORG),
                (JOBS_JOB_READ, OWN),
                (EMPLOYEES_EMPLOYEE_READ, TEAM),
                (EMPLOYEES_JOB_HISTORY_READ, TEAM),
                *DIRECTORY,
            },
        ),
        (
            Role.EMPLOYEE,
            {
                (ORGANISATION_STRUCTURE_READ, ORG),
                (JOBS_JOB_READ, OWN),
                (EMPLOYEES_DIRECTORY_READ, ORG),
                (EMPLOYEES_EMPLOYEE_READ, OWN),
                (EMPLOYEES_SENSITIVE_READ, OWN),
                (EMPLOYEES_SENSITIVE_REVEAL, OWN),
                (EMPLOYEES_CONTACT_UPDATE, OWN),
            },
        ),
        (Role.SUPER_ADMIN, {(PLATFORM_TENANT_MANAGE, Scope.PLATFORM)}),
    ],
)
def test_role_matrix(role: Role, allowed: set[tuple[Permission, Scope]]) -> None:
    for permission in PERMISSIONS.values():
        for scope in permission.scopes:
            expected = (permission, scope) in allowed
            assert has_permission([role], permission, scope) is expected, (
                role,
                permission.key,
                scope,
            )


def test_permissions_are_the_union_over_roles() -> None:
    roles = [Role.HR_MANAGER, Role.EMPLOYEE]
    assert has_permission(roles, AUTH_USER_READ, Scope.ORG)
    assert not has_permission(roles, AUTH_USER_MANAGE, Scope.ORG)
    assert has_permission([*roles, Role.ORG_ADMIN], AUTH_USER_MANAGE, Scope.ORG)


def test_require_passes_or_raises_forbidden() -> None:
    require([Role.ORG_ADMIN], AUTH_USER_MANAGE, Scope.ORG)
    with pytest.raises(Forbidden):
        require([Role.HR_MANAGER], AUTH_USER_MANAGE, Scope.ORG)
    with pytest.raises(Forbidden):
        require([], AUTH_USER_READ, Scope.ORG)


def test_require_rejects_a_scope_the_permission_never_has() -> None:
    # A programming error in the caller, not a denial.
    with pytest.raises(ValueError, match="never granted"):
        require([Role.ORG_ADMIN], AUTH_USER_READ, Scope.PLATFORM)


@pytest.mark.parametrize(
    ("granted", "needed", "allowed"),
    [
        (Scope.ORG, Scope.ORG, True),
        (Scope.ORG, Scope.TEAM, True),
        (Scope.ORG, Scope.OWN, True),
        (Scope.ORG, Scope.PLATFORM, False),
        (Scope.TEAM, Scope.TEAM, True),
        (Scope.TEAM, Scope.OWN, False),
        (Scope.TEAM, Scope.ORG, False),
        (Scope.OWN, Scope.OWN, True),
        (Scope.OWN, Scope.TEAM, False),
        (Scope.PLATFORM, Scope.PLATFORM, True),
        (Scope.PLATFORM, Scope.ORG, False),
    ],
)
def test_scope_coverage(granted: Scope, needed: Scope, allowed: bool) -> None:
    assert scope_covers(granted, needed) is allowed
