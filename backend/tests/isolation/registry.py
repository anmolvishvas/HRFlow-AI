"""Isolation test registry (DATABASE §11.1 step 5).

Every migration that creates a table registers it here in the same PR.
test_rls_coverage fails if the database and this registry disagree.
"""

# Tenant tables: have `organisation_id` and the `tenant_isolation` policy (DATABASE §8.2).
TENANT_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "user_roles",
        "files",
        "organisation_settings",
        "audit_logs",
        "background_jobs",
        "privacy_acknowledgements",
        "email_outbox",
        "departments",
        "designations",
        "locations",
        "employees",
        "employee_sensitive",
        "employee_job_history",
    }
)

# Tenant tables the app role may only INSERT and SELECT (DATABASE §8.1).
APPEND_ONLY_TABLES: frozenset[str] = frozenset(
    {"audit_logs", "privacy_acknowledgements", "employee_job_history"}
)

# Every table grant of the platform role (DATABASE §8.1): no employee data, ever.
# audit_logs only for platform events (organisation_id NULL), through its policy (DB-14).
# DELETE on organisations only undoes a failed tenant create (DB-15); the tenant overview
# view holds counts only.
PLATFORM_GRANTS: dict[str, frozenset[str]] = {
    "organisations": frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"}),
    "audit_logs": frozenset({"SELECT", "INSERT"}),
    "platform.v_tenant_overview": frozenset({"SELECT"}),
}

# Tables with RLS but a special policy instead of the standard one (DATABASE §8.3).
SPECIAL_POLICY_TABLES: dict[str, frozenset[str]] = {
    "organisations": frozenset({"tenant_isolation", "platform_access", "overview_definer"}),
    # No app policy and no app grant: reached only through AUTH_FUNCTIONS (DATABASE §8.4).
    "refresh_tokens": frozenset({"auth_definer"}),
    "user_tokens": frozenset({"auth_definer"}),
}

# Tables the app role must have no grant on at all.
NO_APP_ACCESS_TABLES: frozenset[str] = frozenset({"refresh_tokens", "user_tokens"})

# The only SECURITY DEFINER functions allowed (DATABASE §8.5). Each runs as the owner,
# which reaches its tables through an owner-only policy (OWNER_POLICIES).
AUTH_FUNCTIONS: frozenset[str] = frozenset(
    {
        "auth_user_by_email",
        "auth_refresh_token",
        "auth_issue_refresh_token",
        "auth_rotate_refresh_token",
        "auth_revoke_refresh_family",
        "auth_revoke_user_refresh_tokens",
        "auth_user_token",
        "auth_issue_user_token",
        "auth_consume_user_token",
        # DB-14: Super Admin state and password change.
        "auth_platform_admin",
        "auth_set_platform_admin_password",
    }
)
# DB-11: the worker's sweep lists stranded queued jobs across organisations.
JOB_FUNCTIONS: frozenset[str] = frozenset({"jobs_stale_queued"})
# DB-13: the email sender lists due outbox rows across organisations.
EMAIL_FUNCTIONS: frozenset[str] = frozenset({"email_due_outbox"})
# DB-14: the bootstrap command creates the first Super Admin with the platform role.
PLATFORM_FUNCTIONS: frozenset[str] = frozenset({"auth_bootstrap_platform_admin"})
DEFINER_FUNCTIONS: frozenset[str] = (
    AUTH_FUNCTIONS | JOB_FUNCTIONS | EMAIL_FUNCTIONS | PLATFORM_FUNCTIONS
)

# Owner-only policies the definer functions rely on: name -> (tables, command).
OWNER_POLICIES: dict[str, tuple[frozenset[str], str]] = {
    "auth_definer": (frozenset({"users", "refresh_tokens", "user_tokens"}), "ALL"),
    "jobs_definer": (frozenset({"background_jobs"}), "SELECT"),
    "email_definer": (frozenset({"email_outbox"}), "SELECT"),
    # DB-15: the tenant overview view reads organisations as its owner.
    "overview_definer": (frozenset({"organisations"}), "SELECT"),
}

# Tables deliberately without RLS (DATABASE §8.3), each with its reason.
NO_RLS_TABLES: dict[str, str] = {
    "alembic_version": "Migration bookkeeping; the app role has no grant on it",
}
