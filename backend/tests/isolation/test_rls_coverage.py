"""Release-blocking checks that every table is covered by RLS (DATABASE §8, §11.1)."""

import pytest
from sqlalchemy import Engine, text

from tests.isolation.registry import (
    APPEND_ONLY_TABLES,
    DEFINER_FUNCTIONS,
    NO_APP_ACCESS_TABLES,
    NO_RLS_TABLES,
    OWNER_POLICIES,
    PLATFORM_FUNCTIONS,
    PLATFORM_GRANTS,
    SPECIAL_POLICY_TABLES,
    TENANT_TABLES,
)


@pytest.fixture
def catalogue(owner_engine: Engine) -> dict[str, tuple[bool, bool, set[str], bool]]:
    """table -> (RLS enabled, RLS forced, policy names, has organisation_id)."""
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT c.relname,
                       c.relrowsecurity,
                       c.relforcerowsecurity,
                       COALESCE(array_agg(p.policyname) FILTER (WHERE p.policyname IS NOT NULL),
                                '{}'),
                       EXISTS (SELECT 1 FROM information_schema.columns col
                               WHERE col.table_schema = 'public'
                                 AND col.table_name = c.relname
                                 AND col.column_name = 'organisation_id')
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                LEFT JOIN pg_policies p ON p.schemaname = n.nspname AND p.tablename = c.relname
                WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                GROUP BY c.relname, c.relrowsecurity, c.relforcerowsecurity
            """)
        ).all()
    return {row[0]: (row[1], row[2], set(row[3]), row[4]) for row in rows}


def test_every_table_is_registered(catalogue: dict[str, tuple[bool, bool, set[str], bool]]) -> None:
    registered = TENANT_TABLES | SPECIAL_POLICY_TABLES.keys() | NO_RLS_TABLES.keys()
    assert set(catalogue) - registered == set(), "register new tables in tests/isolation/registry"
    assert registered - set(catalogue) == set(), "registry lists tables that do not exist"


def test_tables_with_organisation_id_are_tenant_tables(
    catalogue: dict[str, tuple[bool, bool, set[str], bool]],
) -> None:
    with_org_column = {name for name, (*_, has_org) in catalogue.items() if has_org}
    assert with_org_column <= TENANT_TABLES | SPECIAL_POLICY_TABLES.keys()


def test_tenant_tables_force_rls_with_tenant_policy(
    catalogue: dict[str, tuple[bool, bool, set[str], bool]],
) -> None:
    for name in TENANT_TABLES:
        enabled, forced, policies, _ = catalogue[name]
        assert enabled, f"{name}: RLS must be enabled"
        assert forced, f"{name}: RLS must be forced"
        assert "tenant_isolation" in policies, f"{name}: missing tenant_isolation policy"


def test_special_tables_force_rls_with_their_policies(
    catalogue: dict[str, tuple[bool, bool, set[str], bool]],
) -> None:
    for name, expected in SPECIAL_POLICY_TABLES.items():
        enabled, forced, policies, _ = catalogue[name]
        assert enabled, f"{name}: RLS must be enabled"
        assert forced, f"{name}: RLS must be forced"
        assert policies == expected, f"{name}: unexpected policies {policies}"


def test_runtime_roles_cannot_bypass_rls(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT rolname, rolsuper, rolbypassrls FROM pg_roles
                WHERE rolname IN ('hrflow_owner', 'hrflow_app', 'hrflow_platform')
            """)
        ).all()
    assert {row[0] for row in rows} == {"hrflow_owner", "hrflow_app", "hrflow_platform"}
    assert all(not row[1] and not row[2] for row in rows)


def test_platform_role_grants_match_the_registry(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT CASE table_schema WHEN 'public' THEN table_name
                            ELSE table_schema || '.' || table_name END,
                       array_agg(privilege_type::text)
                FROM information_schema.role_table_grants
                WHERE grantee = 'hrflow_platform'
                GROUP BY table_schema, table_name
            """)
        ).all()
    assert {row[0]: frozenset(row[1]) for row in rows} == PLATFORM_GRANTS


def test_app_role_grants_match_the_registry(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT table_name, array_agg(privilege_type::text)
                FROM information_schema.role_table_grants
                WHERE grantee = 'hrflow_app' AND table_schema = 'public'
                GROUP BY table_name
            """)
        ).all()
    grants = {row[0]: set(row[1]) for row in rows}
    for name in TENANT_TABLES:
        expected = (
            {"SELECT", "INSERT"}
            if name in APPEND_ONLY_TABLES
            else {"SELECT", "INSERT", "UPDATE", "DELETE"}
        )
        assert grants.get(name) == expected, f"{name}: hrflow_app has {grants.get(name)}"
    for name in NO_APP_ACCESS_TABLES:
        assert name not in grants, f"{name}: hrflow_app must have no grant"


def test_owner_only_policies_apply_to_the_owner_role_only(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT policyname, tablename, roles::text[], cmd FROM pg_policies
                WHERE schemaname = 'public' AND 'hrflow_owner' = ANY (roles)
            """)
        ).all()
    found: dict[str, set[str]] = {}
    for policy, table, roles, command in rows:
        assert policy in OWNER_POLICIES, f"{table}: unexpected owner policy {policy}"
        assert roles == ["hrflow_owner"], f"{table}.{policy}: {roles}"
        assert command == OWNER_POLICIES[policy][1], f"{table}.{policy}: {command}"
        found.setdefault(policy, set()).add(table)
    assert {name: frozenset(tables) for name, tables in found.items()} == {
        name: tables for name, (tables, _) in OWNER_POLICIES.items()
    }


def test_security_definer_functions_are_the_listed_ones(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT p.proname,
                       pg_get_userbyid(p.proowner),
                       coalesce(p.proconfig, '{}'),
                       has_function_privilege('hrflow_app', p.oid, 'EXECUTE'),
                       has_function_privilege('hrflow_platform', p.oid, 'EXECUTE')
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'public' AND p.prosecdef
            """)
        ).all()
    assert {row[0] for row in rows} == DEFINER_FUNCTIONS
    for name, owner, config, app_can, platform_can in rows:
        assert owner == "hrflow_owner", name
        assert "search_path=pg_catalog, public, pg_temp" in config, f"{name}: {config}"
        platform_only = name in PLATFORM_FUNCTIONS
        assert app_can is not platform_only, f"{name}: hrflow_app execute is {app_can}"
        assert platform_can is platform_only, f"{name}: hrflow_platform execute is {platform_can}"
