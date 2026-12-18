"""Employees: the record, its Restricted data and its job history.

Phase 4 (DATABASE §5.3; PRD FR-EMP-03 to FR-EMP-06, NFR-SEC-05).

- `employees` holds the current job attributes and is versioned for
  optimistic concurrency (API §2.3).
- `employee_sensitive` holds the Restricted fields as AES-256-GCM ciphertext
  (DATABASE §9.2) plus last-4 hints for masked display. One row per employee.
- `employee_job_history` is append-only: the app role may only add and read rows.

Also adds `departments.head_employee_id`, deferred from migration 0010 (DB-17).
`employees.leave_policy_id` waits for `leave_policies` (DB-18).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-18
"""

from alembic import op

from migrations.helpers import (
    APPEND_ONLY,
    add_updated_at_trigger,
    enable_tenant_rls,
    grant_app,
)

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | None = None
depends_on: str | None = None

EMPLOYMENT_TYPES = "'full_time', 'part_time', 'contract', 'intern'"


def _references(table: str, column: str, target: str) -> str:
    """A composite tenant foreign key (DATABASE §2.3)."""
    name = f"fk_{table}_{column.removesuffix('_id')}"
    return f"""
            CONSTRAINT {name} FOREIGN KEY (organisation_id, {column})
                REFERENCES {target} (organisation_id, id)"""


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE employees (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            created_by uuid,
            updated_by uuid,
            version integer NOT NULL DEFAULT 1,
            user_id uuid,
            employee_code text NOT NULL,
            first_name text NOT NULL,
            last_name text,
            work_email citext NOT NULL,
            phone text,
            department_id uuid NOT NULL,
            designation_id uuid NOT NULL,
            location_id uuid NOT NULL,
            manager_id uuid,
            employment_type text NOT NULL,
            status text NOT NULL DEFAULT 'onboarding',
            date_of_joining date NOT NULL,
            probation_end_date date,
            exit_date date,
            exit_reason text,
            CONSTRAINT pk_employees PRIMARY KEY (id),
            CONSTRAINT uq_employees_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT uq_employees_user_id UNIQUE (user_id),
            CONSTRAINT uq_employees_organisation_id_employee_code
                UNIQUE (organisation_id, employee_code),
            CONSTRAINT uq_employees_organisation_id_work_email
                UNIQUE (organisation_id, work_email),
            CONSTRAINT fk_employees_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            {_references("employees", "created_by", "users")},
            {_references("employees", "updated_by", "users")},
            {_references("employees", "user_id", "users")},
            {_references("employees", "department_id", "departments")},
            {_references("employees", "designation_id", "designations")},
            {_references("employees", "location_id", "locations")},
            {_references("employees", "manager_id", "employees")},
            CONSTRAINT ck_employees_version CHECK (version >= 1),
            CONSTRAINT ck_employees_employee_code
                CHECK (char_length(employee_code) BETWEEN 1 AND 30),
            CONSTRAINT ck_employees_first_name CHECK (char_length(first_name) BETWEEN 1 AND 100),
            CONSTRAINT ck_employees_last_name CHECK (char_length(last_name) BETWEEN 1 AND 100),
            CONSTRAINT ck_employees_phone CHECK (phone ~ '^\\+[1-9][0-9]{{6,14}}$'),
            CONSTRAINT ck_employees_manager_not_self CHECK (manager_id <> id),
            CONSTRAINT ck_employees_employment_type CHECK (employment_type IN ({EMPLOYMENT_TYPES})),
            CONSTRAINT ck_employees_status
                CHECK (status IN ('onboarding', 'active', 'notice', 'exited')),
            CONSTRAINT ck_employees_probation_end_date
                CHECK (probation_end_date >= date_of_joining),
            -- An employee on notice may already have a planned exit date.
            CONSTRAINT ck_employees_exit_date CHECK (status <> 'exited' OR exit_date IS NOT NULL),
            CONSTRAINT ck_employees_exit_after_joining CHECK (exit_date >= date_of_joining)
        )
    """)
    op.execute("CREATE INDEX ix_employees_organisation_id ON employees (organisation_id)")
    # DATABASE §10: directory filters, and the reporting tree and team scope checks.
    op.execute("""
        CREATE INDEX ix_employees_organisation_id_status_department_id
            ON employees (organisation_id, status, department_id)
    """)
    op.execute(
        "CREATE INDEX ix_employees_organisation_id_manager_id"
        " ON employees (organisation_id, manager_id)"
    )

    hints = ("pan", "uan", "esi", "bank_account")
    op.execute(f"""
        CREATE TABLE employee_sensitive (
            employee_id uuid NOT NULL,
            organisation_id uuid NOT NULL,
            date_of_birth_enc bytea,
            gender_enc bytea,
            personal_address_enc bytea,
            emergency_contact_enc bytea,
            pan_enc bytea,
            pan_hint text,
            uan_enc bytea,
            uan_hint text,
            esi_number_enc bytea,
            esi_hint text,
            bank_account_enc bytea,
            bank_account_hint text,
            bank_ifsc_enc bytea,
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid,
            CONSTRAINT pk_employee_sensitive PRIMARY KEY (employee_id),
            CONSTRAINT fk_employee_sensitive_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_employee_sensitive_employee FOREIGN KEY (organisation_id, employee_id)
                REFERENCES employees (organisation_id, id) ON DELETE CASCADE,
            {_references("employee_sensitive", "updated_by", "users")},
            {
        ",".join(
            f'''
            CONSTRAINT ck_employee_sensitive_{h}_hint CHECK (char_length({h}_hint) <= 4)'''
            for h in hints
        )
    }
        )
    """)

    op.execute(f"""
        CREATE TABLE employee_job_history (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            employee_id uuid NOT NULL,
            effective_from date NOT NULL,
            department_id uuid NOT NULL,
            designation_id uuid NOT NULL,
            location_id uuid NOT NULL,
            manager_id uuid,
            employment_type text NOT NULL,
            change_reason text NOT NULL,
            recorded_by uuid,
            CONSTRAINT pk_employee_job_history PRIMARY KEY (id),
            CONSTRAINT uq_employee_job_history_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT uq_employee_job_history_employee_id_effective_from
                UNIQUE (employee_id, effective_from),
            CONSTRAINT fk_employee_job_history_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            {_references("employee_job_history", "employee_id", "employees")},
            {_references("employee_job_history", "department_id", "departments")},
            {_references("employee_job_history", "designation_id", "designations")},
            {_references("employee_job_history", "location_id", "locations")},
            {_references("employee_job_history", "manager_id", "employees")},
            {_references("employee_job_history", "recorded_by", "users")},
            CONSTRAINT ck_employee_job_history_employment_type
                CHECK (employment_type IN ({EMPLOYMENT_TYPES})),
            CONSTRAINT ck_employee_job_history_change_reason CHECK (change_reason IN (
                'joining', 'transfer', 'promotion', 'manager_change', 'correction'
            ))
        )
    """)
    op.execute(
        "CREATE INDEX ix_employee_job_history_organisation_id"
        " ON employee_job_history (organisation_id)"
    )

    # DB-17: the department head, now that employees exist.
    op.execute(f"""
        ALTER TABLE departments ADD COLUMN head_employee_id uuid,
            ADD {_references("departments", "head_employee_id", "employees").strip()}
    """)

    for table in ("employees", "employee_sensitive"):
        add_updated_at_trigger(table)
    for table in ("employees", "employee_sensitive", "employee_job_history"):
        enable_tenant_rls(table)
    grant_app("employees")
    grant_app("employee_sensitive")
    grant_app("employee_job_history", APPEND_ONLY)


def downgrade() -> None:
    op.execute("ALTER TABLE departments DROP COLUMN head_employee_id")
    op.execute("DROP TABLE employee_job_history")
    op.execute("DROP TABLE employee_sensitive")
    op.execute("DROP TABLE employees")
