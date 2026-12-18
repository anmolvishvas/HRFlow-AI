"""Organisation structure: departments, designations and locations.

Phase 4 (DATABASE §5.2; PRD FR-EMP-02).

Small per-tenant lists that employees point at. Rows are soft-deleted
(`deleted_at`), so employee history keeps its references; names are unique
among active rows only. `departments.head_employee_id` is added with
`employees`, which it references (DB-17).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-18
"""

from alembic import op

from migrations.helpers import add_updated_at_trigger, enable_tenant_rls, grant_app

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | None = None
depends_on: str | None = None

TABLES = ("departments", "designations", "locations")


def _base_columns(table: str) -> str:
    """The [T], [A] and [D] column sets with their keys (DATABASE §2.1, §2.3)."""
    return f"""
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            created_by uuid,
            updated_by uuid,
            deleted_at timestamptz,
            CONSTRAINT pk_{table} PRIMARY KEY (id),
            CONSTRAINT uq_{table}_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT fk_{table}_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_{table}_created_by FOREIGN KEY (organisation_id, created_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT fk_{table}_updated_by FOREIGN KEY (organisation_id, updated_by)
                REFERENCES users (organisation_id, id),"""


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE departments ({_base_columns("departments")}
            name citext NOT NULL,
            code text,
            CONSTRAINT ck_departments_name CHECK (char_length(name) BETWEEN 1 AND 120),
            CONSTRAINT ck_departments_code CHECK (char_length(code) BETWEEN 1 AND 20)
        )
    """)
    op.execute(f"""
        CREATE TABLE designations ({_base_columns("designations")}
            title citext NOT NULL,
            level smallint,
            CONSTRAINT ck_designations_title CHECK (char_length(title) BETWEEN 1 AND 120),
            CONSTRAINT ck_designations_level CHECK (level BETWEEN 1 AND 20)
        )
    """)
    # FR-PAY-03: the state decides Professional Tax. ISO 3166-2:IN codes without the
    # country prefix (`GJ`); the service checks the list of current codes (DB-17).
    op.execute(f"""
        CREATE TABLE locations ({_base_columns("locations")}
            name citext NOT NULL,
            city text,
            state_code text NOT NULL,
            country_code char(2) NOT NULL DEFAULT 'IN',
            CONSTRAINT ck_locations_name CHECK (char_length(name) BETWEEN 1 AND 120),
            CONSTRAINT ck_locations_city CHECK (char_length(city) BETWEEN 1 AND 120),
            CONSTRAINT ck_locations_state_code CHECK (state_code ~ '^[A-Z]{{2}}$'),
            CONSTRAINT ck_locations_country_code CHECK (country_code ~ '^[A-Z]{{2}}$')
        )
    """)
    # Names are unique among active rows only, so a deleted name can be reused.
    for table, column in (
        ("departments", "name"),
        ("designations", "title"),
        ("locations", "name"),
    ):
        op.execute(f"""
            CREATE UNIQUE INDEX uq_{table}_organisation_id_{column} ON {table}
                (organisation_id, {column}) WHERE deleted_at IS NULL
        """)
    for table in TABLES:
        op.execute(f"CREATE INDEX ix_{table}_organisation_id ON {table} (organisation_id)")
        add_updated_at_trigger(table)
        enable_tenant_rls(table)
        grant_app(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
