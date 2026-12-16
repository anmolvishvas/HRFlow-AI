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
    }
)

# Tenant tables the app role may only INSERT and SELECT (DATABASE §8.1).
APPEND_ONLY_TABLES: frozenset[str] = frozenset({"audit_logs"})

# Tables with RLS but a special policy instead of the standard one (DATABASE §8.3).
SPECIAL_POLICY_TABLES: dict[str, frozenset[str]] = {
    "organisations": frozenset({"tenant_isolation", "platform_access"}),
}

# Tables deliberately without RLS (DATABASE §8.3), each with its reason.
NO_RLS_TABLES: dict[str, str] = {
    "alembic_version": "Migration bookkeeping; the app role has no grant on it",
}
