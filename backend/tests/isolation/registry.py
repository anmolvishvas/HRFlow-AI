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
    }
)

# Tenant tables the app role may only INSERT and SELECT (DATABASE §8.1).
APPEND_ONLY_TABLES: frozenset[str] = frozenset({"audit_logs", "privacy_acknowledgements"})

# Tables with RLS but a special policy instead of the standard one (DATABASE §8.3).
SPECIAL_POLICY_TABLES: dict[str, frozenset[str]] = {
    "organisations": frozenset({"tenant_isolation", "platform_access"}),
    # No app policy and no app grant: reached only through AUTH_FUNCTIONS (DATABASE §8.4).
    "refresh_tokens": frozenset({"auth_definer"}),
    "user_tokens": frozenset({"auth_definer"}),
}

# Tables the app role must have no grant on at all.
NO_APP_ACCESS_TABLES: frozenset[str] = frozenset({"refresh_tokens", "user_tokens"})

# The only SECURITY DEFINER functions allowed (DATABASE §8.5). Each runs as the owner,
# which reaches the tables above through an `auth_definer` policy for that role only.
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
    }
)

# Tables deliberately without RLS (DATABASE §8.3), each with its reason.
NO_RLS_TABLES: dict[str, str] = {
    "alembic_version": "Migration bookkeeping; the app role has no grant on it",
}
