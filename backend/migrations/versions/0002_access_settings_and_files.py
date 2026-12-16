"""Users, roles, organisation settings and files.

Baseline step 2, first part (DATABASE §5.1, §5.15, §11.1). Every table is
tenant-scoped with forced RLS, and every tenant-to-tenant foreign key includes
`organisation_id` so a row can never point at another organisation's data
(DATABASE §2.3, DB-05).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16
"""

from alembic import op

from migrations.helpers import add_updated_at_trigger, enable_tenant_rls, grant_app

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # FR-AUTH-01/04/09. organisation_id is NULL only for Super Admins, whose rows
    # no tenant can see (DATABASE §8.3). Email is globally unique (DB-01).
    op.execute("""
        CREATE TABLE users (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            email citext NOT NULL,
            password_hash text,
            status text NOT NULL,
            is_platform_admin boolean NOT NULL DEFAULT false,
            token_version integer NOT NULL DEFAULT 1,
            last_login_at timestamptz,
            CONSTRAINT pk_users PRIMARY KEY (id),
            CONSTRAINT uq_users_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT uq_users_email UNIQUE (email),
            CONSTRAINT fk_users_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT ck_users_status CHECK (status IN ('invited', 'active', 'deactivated')),
            CONSTRAINT ck_users_platform_admin
                CHECK ((organisation_id IS NULL) = is_platform_admin),
            CONSTRAINT ck_users_token_version CHECK (token_version >= 1)
        )
    """)

    # PRD §4, §14
    op.execute("""
        CREATE TABLE user_roles (
            organisation_id uuid NOT NULL,
            user_id uuid NOT NULL,
            role text NOT NULL,
            granted_by uuid,
            granted_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role),
            CONSTRAINT fk_user_roles_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_user_roles_user FOREIGN KEY (organisation_id, user_id)
                REFERENCES users (organisation_id, id),
            CONSTRAINT fk_user_roles_granted_by FOREIGN KEY (organisation_id, granted_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_user_roles_role CHECK (
                role IN ('org_admin', 'hr_manager', 'recruiter', 'manager', 'employee')
            )
        )
    """)
    op.execute("CREATE INDEX ix_user_roles_organisation_id ON user_roles (organisation_id)")

    # FR-DOC-01. Storage keys are random; original names are sanitised by the service.
    op.execute("""
        CREATE TABLE files (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            storage_key text NOT NULL,
            original_name text NOT NULL,
            content_type text NOT NULL,
            size_bytes bigint NOT NULL,
            sha256 bytea NOT NULL,
            purpose text NOT NULL,
            uploaded_by uuid,
            CONSTRAINT pk_files PRIMARY KEY (id),
            CONSTRAINT uq_files_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT uq_files_storage_key UNIQUE (storage_key),
            CONSTRAINT fk_files_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_files_uploaded_by FOREIGN KEY (organisation_id, uploaded_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_files_size_bytes CHECK (size_bytes > 0),
            CONSTRAINT ck_files_sha256 CHECK (octet_length(sha256) = 32),
            CONSTRAINT ck_files_purpose CHECK (purpose IN (
                'employee_document', 'policy_document', 'resume', 'payslip',
                'course_material', 'logo', 'import'
            ))
        )
    """)

    # FR-EMP-01, FR-ATT-02, FR-LLM-07, FR-ADM-01, PRD §15.4. One row per organisation,
    # created with tenant defaults by the organisation service (DATABASE §11.2).
    op.execute("""
        CREATE TABLE organisation_settings (
            organisation_id uuid NOT NULL,
            timezone text NOT NULL DEFAULT 'Asia/Kolkata',
            currency char(3) NOT NULL DEFAULT 'INR',
            financial_year_start_month smallint NOT NULL DEFAULT 4,
            leave_year_start_month smallint NOT NULL DEFAULT 1,
            working_days smallint[] NOT NULL DEFAULT '{1,2,3,4,5}',
            full_day_min_minutes smallint NOT NULL DEFAULT 480,
            half_day_min_minutes smallint NOT NULL DEFAULT 240,
            lop_proration_method text NOT NULL,
            logo_file_id uuid,
            ai_enabled boolean NOT NULL DEFAULT true,
            ai_features jsonb NOT NULL,
            ai_monthly_token_budget bigint NOT NULL,
            llm_debug_logging_until timestamptz,
            retention_days jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid,
            CONSTRAINT pk_organisation_settings PRIMARY KEY (organisation_id),
            CONSTRAINT fk_organisation_settings_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_organisation_settings_logo_file
                FOREIGN KEY (organisation_id, logo_file_id) REFERENCES files (organisation_id, id),
            CONSTRAINT fk_organisation_settings_updated_by FOREIGN KEY (organisation_id, updated_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_organisation_settings_currency CHECK (currency = 'INR'),
            CONSTRAINT ck_organisation_settings_financial_year_start_month
                CHECK (financial_year_start_month BETWEEN 1 AND 12),
            CONSTRAINT ck_organisation_settings_leave_year_start_month
                CHECK (leave_year_start_month BETWEEN 1 AND 12),
            CONSTRAINT ck_organisation_settings_working_days CHECK (
                cardinality(working_days) BETWEEN 1 AND 7
                AND working_days <@ ARRAY[1, 2, 3, 4, 5, 6, 7]::smallint[]
            ),
            CONSTRAINT ck_organisation_settings_day_minutes
                CHECK (half_day_min_minutes > 0 AND full_day_min_minutes > half_day_min_minutes),
            CONSTRAINT ck_organisation_settings_lop_proration_method
                CHECK (lop_proration_method IN ('calendar_days', 'working_days')),
            CONSTRAINT ck_organisation_settings_ai_features
                CHECK (jsonb_typeof(ai_features) = 'object'),
            CONSTRAINT ck_organisation_settings_ai_monthly_token_budget
                CHECK (ai_monthly_token_budget > 0),
            CONSTRAINT ck_organisation_settings_retention_days
                CHECK (jsonb_typeof(retention_days) = 'object')
        )
    """)

    for table in ("users", "user_roles", "files", "organisation_settings"):
        enable_tenant_rls(table)
        grant_app(table)
    for table in ("users", "files", "organisation_settings"):
        add_updated_at_trigger(table)


def downgrade() -> None:
    op.execute("DROP TABLE organisation_settings")
    op.execute("DROP TABLE files")
    op.execute("DROP TABLE user_roles")
    op.execute("DROP TABLE users")
