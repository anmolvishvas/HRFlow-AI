"""Tenancy functions and the organisations table.

Baseline step 1 (DATABASE §11.1): the functions every tenant policy uses, the
updated_at backstop trigger, and `organisations` with its special policies
(DATABASE §5.1, §6.2, §8.2, §8.3). Roles and extensions are created by
infra/postgres/init, because creating them needs the superuser.

Revision ID: 0001
Revises:
Create Date: 2026-12-16
"""

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Fails closed: a missing or empty setting gives NULL, which matches no row (DATABASE §8.2).
    op.execute("""
        CREATE FUNCTION app_current_org() RETURNS uuid
        LANGUAGE sql STABLE
        AS $$ SELECT NULLIF(current_setting('app.org_id', true), '')::uuid $$
    """)
    op.execute("""
        CREATE FUNCTION app_current_user() RETURNS uuid
        LANGUAGE sql STABLE
        AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
    """)
    # Backstop only: the application sets updated_at; this covers an update that forgot to.
    op.execute("""
        CREATE FUNCTION set_updated_at() RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
                NEW.updated_at := now();
            END IF;
            RETURN NEW;
        END
        $$
    """)

    # FR-AUTH-11
    op.execute("""
        CREATE TABLE organisations (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            name text NOT NULL,
            slug citext NOT NULL,
            status text NOT NULL DEFAULT 'active',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_organisations PRIMARY KEY (id),
            CONSTRAINT uq_organisations_slug UNIQUE (slug),
            CONSTRAINT ck_organisations_name CHECK (char_length(name) BETWEEN 2 AND 120),
            CONSTRAINT ck_organisations_slug CHECK (slug::text ~ '^[a-z0-9-]{3,40}$'),
            CONSTRAINT ck_organisations_status CHECK (status IN ('active', 'suspended'))
        )
    """)
    op.execute("""
        CREATE TRIGGER trg_set_updated_at BEFORE UPDATE ON organisations
        FOR EACH ROW EXECUTE FUNCTION set_updated_at()
    """)

    # DATABASE §8.3: a tenant reads only its own row; the platform role sees all.
    op.execute("ALTER TABLE organisations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organisations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation ON organisations FOR SELECT TO hrflow_app
        USING (id = app_current_org())
    """)
    op.execute("""
        CREATE POLICY platform_access ON organisations TO hrflow_platform
        USING (true) WITH CHECK (true)
    """)
    op.execute("GRANT SELECT ON organisations TO hrflow_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON organisations TO hrflow_platform")


def downgrade() -> None:
    op.execute("DROP TABLE organisations")
    op.execute("DROP FUNCTION set_updated_at()")
    op.execute("DROP FUNCTION app_current_user()")
    op.execute("DROP FUNCTION app_current_org()")
