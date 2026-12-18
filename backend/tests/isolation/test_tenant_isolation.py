"""Cross-tenant read and write attempts at the SQL level, as the app role.

Release blocker (ARCHITECTURE §16, DATABASE §8.2, §2.3). Runs against every
table in the isolation registry, so new tenant tables are covered as soon as
they are registered with a factory.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.isolation.factories import FACTORIES, make_employee, make_file, make_user
from tests.isolation.registry import APPEND_ONLY_TABLES, TENANT_TABLES

pytestmark = pytest.mark.usefixtures("clean_database")


@dataclass(frozen=True)
class TwoTenants:
    org_a: uuid.UUID
    org_b: uuid.UUID


@contextmanager
def tenant(app_engine: Engine, org_id: uuid.UUID) -> Iterator[Connection]:
    """A transaction as the app role inside `org_id`'s context (like Database.transaction)."""
    with app_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": str(org_id)}
        )
        yield connection


@pytest.fixture
def tenants(platform_engine: Engine, app_engine: Engine) -> TwoTenants:
    with platform_engine.begin() as connection:
        org_a, org_b = (
            connection.execute(
                text("INSERT INTO organisations (name, slug) VALUES (:n, :s) RETURNING id"),
                {"n": f"Org {slug}", "s": slug},
            ).scalar_one()
            for slug in ("org-a", "org-b")
        )
    for org_id in (org_a, org_b):
        with tenant(app_engine, org_id) as connection:
            for factory in FACTORIES.values():
                factory(connection, org_id)
    return TwoTenants(org_a=org_a, org_b=org_b)


def test_every_tenant_table_has_a_factory() -> None:
    assert set(FACTORIES) == TENANT_TABLES


@pytest.mark.parametrize("table", sorted(TENANT_TABLES))
class TestTenantTable:
    def test_without_context_no_rows_are_visible(
        self, table: str, tenants: TwoTenants, app_engine: Engine
    ) -> None:
        with app_engine.begin() as connection:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0

    def test_only_own_rows_are_visible(
        self, table: str, tenants: TwoTenants, app_engine: Engine
    ) -> None:
        with tenant(app_engine, tenants.org_a) as connection:
            orgs = set(
                connection.execute(text(f"SELECT DISTINCT organisation_id FROM {table}")).scalars()
            )
        assert orgs == {tenants.org_a}

    def test_cannot_insert_into_another_organisation(
        self, table: str, tenants: TwoTenants, app_engine: Engine
    ) -> None:
        with (
            pytest.raises(DBAPIError, match="row-level security"),
            tenant(app_engine, tenants.org_a) as connection,
        ):
            FACTORIES[table](connection, tenants.org_b)


@pytest.mark.parametrize("table", sorted(TENANT_TABLES - APPEND_ONLY_TABLES))
class TestMutableTenantTable:
    def test_cannot_update_or_delete_another_organisations_rows(
        self, table: str, tenants: TwoTenants, app_engine: Engine
    ) -> None:
        with tenant(app_engine, tenants.org_a) as connection:
            params = {"org_b": tenants.org_b}
            updated = connection.execute(
                text(
                    f"UPDATE {table} SET organisation_id = organisation_id "
                    "WHERE organisation_id = :org_b"
                ),
                params,
            )
            deleted = connection.execute(
                text(f"DELETE FROM {table} WHERE organisation_id = :org_b"), params
            )
        assert (updated.rowcount, deleted.rowcount) == (0, 0)

    def test_cannot_move_own_rows_to_another_organisation(
        self, table: str, tenants: TwoTenants, app_engine: Engine
    ) -> None:
        with (
            pytest.raises(DBAPIError, match="row-level security"),
            tenant(app_engine, tenants.org_a) as connection,
        ):
            connection.execute(
                text(f"UPDATE {table} SET organisation_id = :org_b"), {"org_b": tenants.org_b}
            )


@pytest.mark.parametrize("table", sorted(APPEND_ONLY_TABLES))
@pytest.mark.parametrize(
    "statement", ["UPDATE {table} SET organisation_id = organisation_id", "DELETE FROM {table}"]
)
def test_append_only_table_rejects_update_and_delete(
    table: str, statement: str, tenants: TwoTenants, app_engine: Engine
) -> None:
    # FR-AUD-03: even the organisation's own rows cannot be changed or removed.
    with (
        pytest.raises(DBAPIError, match="permission denied"),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(text(statement.format(table=table)))


def _user_in(app_engine: Engine, org_id: uuid.UUID) -> uuid.UUID:
    with tenant(app_engine, org_id) as connection:
        return make_user(connection, org_id)


def test_role_cannot_reference_a_user_of_another_organisation(
    tenants: TwoTenants, app_engine: Engine
) -> None:
    user_b = _user_in(app_engine, tenants.org_b)
    with (
        pytest.raises(IntegrityError, match="fk_user_roles_user"),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(
            text(
                "INSERT INTO user_roles (organisation_id, user_id, role) "
                "VALUES (:org_a, :user_b, 'employee')"
            ),
            {"org_a": tenants.org_a, "user_b": user_b},
        )


def test_file_cannot_record_an_uploader_from_another_organisation(
    tenants: TwoTenants, app_engine: Engine
) -> None:
    user_b = _user_in(app_engine, tenants.org_b)
    with tenant(app_engine, tenants.org_a) as connection:
        file_id = make_file(connection, tenants.org_a)
    with (
        pytest.raises(IntegrityError, match="fk_files_uploaded_by"),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(
            text("UPDATE files SET uploaded_by = :user_b WHERE id = :file_id"),
            {"user_b": user_b, "file_id": file_id},
        )


def test_settings_cannot_use_a_logo_from_another_organisation(
    tenants: TwoTenants, app_engine: Engine
) -> None:
    with tenant(app_engine, tenants.org_b) as connection:
        file_b = make_file(connection, tenants.org_b)
    with (
        pytest.raises(IntegrityError, match="fk_organisation_settings_logo_file"),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(
            text("UPDATE organisation_settings SET logo_file_id = :file_b"), {"file_b": file_b}
        )


@pytest.mark.parametrize("table", ["departments", "designations", "locations"])
def test_org_structure_cannot_record_an_actor_from_another_organisation(
    tenants: TwoTenants, app_engine: Engine, table: str
) -> None:
    user_b = _user_in(app_engine, tenants.org_b)
    with tenant(app_engine, tenants.org_a) as connection:
        row_id = FACTORIES[table](connection, tenants.org_a)
    for column in ("created_by", "updated_by"):
        with (
            pytest.raises(IntegrityError, match=f"fk_{table}_{column}"),
            tenant(app_engine, tenants.org_a) as connection,
        ):
            connection.execute(
                text(f"UPDATE {table} SET {column} = :user_b WHERE id = :row_id"),
                {"user_b": user_b, "row_id": row_id},
            )


@pytest.mark.parametrize(
    ("table", "column", "target", "constraint"),
    [
        ("employees", "department_id", "departments", "fk_employees_department"),
        ("employees", "designation_id", "designations", "fk_employees_designation"),
        ("employees", "location_id", "locations", "fk_employees_location"),
        ("employees", "manager_id", "employees", "fk_employees_manager"),
        ("employees", "user_id", "users", "fk_employees_user"),
        ("departments", "head_employee_id", "employees", "fk_departments_head_employee"),
    ],
)
def test_an_employee_link_cannot_point_at_another_organisation(
    tenants: TwoTenants, app_engine: Engine, table: str, column: str, target: str, constraint: str
) -> None:
    with tenant(app_engine, tenants.org_b) as connection:
        target_b = FACTORIES[target](connection, tenants.org_b)
    with tenant(app_engine, tenants.org_a) as connection:
        row_id = FACTORIES[table](connection, tenants.org_a)
    with (
        pytest.raises(IntegrityError, match=constraint),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(
            text(f"UPDATE {table} SET {column} = :target WHERE id = :row_id"),
            {"target": target_b, "row_id": row_id},
        )


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "INSERT INTO employee_sensitive (employee_id, organisation_id)"
            " VALUES (:employee_b, :org_a)",
            "fk_employee_sensitive_employee",
        ),
        (
            "INSERT INTO employee_job_history (organisation_id, employee_id, effective_from, "
            "department_id, designation_id, location_id, employment_type, change_reason) "
            "SELECT :org_a, :employee_b, DATE '2026-02-01', department_id, designation_id, "
            "location_id, 'full_time', 'transfer' FROM employees WHERE organisation_id = :org_a "
            "LIMIT 1",
            "fk_employee_job_history_employee",
        ),
    ],
)
def test_employee_records_cannot_belong_to_another_organisations_employee(
    tenants: TwoTenants, app_engine: Engine, statement: str, constraint: str
) -> None:
    with tenant(app_engine, tenants.org_b) as connection:
        employee_b = make_employee(connection, tenants.org_b)
    with (
        pytest.raises(IntegrityError, match=constraint),
        tenant(app_engine, tenants.org_a) as connection,
    ):
        connection.execute(text(statement), {"employee_b": employee_b, "org_a": tenants.org_a})
