"""Departments, designations and locations: constraints added by migration 0010
(DATABASE §5.2, DB-17; PRD FR-EMP-02). Cross-tenant checks are in tests/isolation."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.usefixtures("clean_database")

# (table, name column, extra columns for a valid row)
TABLES = [
    ("departments", "name", ""),
    ("designations", "title", ""),
    ("locations", "name", ", state_code"),
]


@pytest.fixture
def org_id(platform_engine: Engine) -> uuid.UUID:
    with platform_engine.begin() as connection:
        created: uuid.UUID = connection.execute(
            text(
                "INSERT INTO organisations (name, slug) VALUES ('Structure Org', :s) RETURNING id"
            ),
            {"s": f"structure-{uuid.uuid4().hex[:8]}"},
        ).scalar_one()
    return created


@contextmanager
def tenant(app_engine: Engine, org_id: uuid.UUID) -> Iterator[Connection]:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        yield connection


def insert(connection: Connection, table: str, column: str, extra: str, value: str) -> uuid.UUID:
    values = ", 'GJ'" if extra else ""
    row_id: uuid.UUID = connection.execute(
        text(
            f"INSERT INTO {table} (organisation_id, {column}{extra}) "  # noqa: S608 - fixed names
            f"VALUES (app_current_org(), :v{values}) RETURNING id"
        ),
        {"v": value},
    ).scalar_one()
    return row_id


@pytest.mark.parametrize(("table", "column", "extra"), TABLES)
def test_names_are_unique_among_active_rows_ignoring_case(
    app_engine: Engine, org_id: uuid.UUID, table: str, column: str, extra: str
) -> None:
    with tenant(app_engine, org_id) as connection:
        first = insert(connection, table, column, extra, "Finance")
    with (
        pytest.raises(IntegrityError, match=f"uq_{table}_organisation_id_{column}"),
        tenant(app_engine, org_id) as connection,
    ):
        insert(connection, table, column, extra, "FINANCE")

    # Once the first is soft-deleted, the name can be used again.
    with tenant(app_engine, org_id) as connection:
        connection.execute(
            text(f"UPDATE {table} SET deleted_at = now() WHERE id = :id"),  # noqa: S608 - fixed name
            {"id": first},
        )
        insert(connection, table, column, extra, "Finance")


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "INSERT INTO departments (organisation_id, name) VALUES (app_current_org(), '')",
            "ck_departments_name",
        ),
        (
            "INSERT INTO departments (organisation_id, name, code) "
            "VALUES (app_current_org(), 'Sales', '')",
            "ck_departments_code",
        ),
        (
            "INSERT INTO designations (organisation_id, title, level) "
            "VALUES (app_current_org(), 'Analyst', 21)",
            "ck_designations_level",
        ),
        (
            "INSERT INTO locations (organisation_id, name, state_code) "
            "VALUES (app_current_org(), 'Head office', 'IN-GJ')",
            "ck_locations_state_code",
        ),
        (
            "INSERT INTO locations (organisation_id, name, state_code, country_code) "
            "VALUES (app_current_org(), 'Head office', 'GJ', 'in')",
            "ck_locations_country_code",
        ),
    ],
)
def test_checks_reject_invalid_values(
    app_engine: Engine, org_id: uuid.UUID, statement: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint), tenant(app_engine, org_id) as connection:
        connection.execute(text(statement))


def test_a_location_defaults_to_india(app_engine: Engine, org_id: uuid.UUID) -> None:
    with tenant(app_engine, org_id) as connection:
        row_id = insert(connection, "locations", "name", ", state_code", "Head office")
        country = connection.execute(
            text("SELECT country_code FROM locations WHERE id = :id"), {"id": row_id}
        ).scalar_one()
    assert country == "IN"
