"""Super Admin sign-in, bootstrap and platform audit events.

Phase 3 (DATABASE §6, §8.1, §8.3, §8.5, §11.2; decision DB-14).

Super Admin rows have no organisation, so RLS hides them from every tenant
context and the platform role has no grant on `users`. As for login (DB-10),
narrow SECURITY DEFINER functions reach them:

- `auth_platform_admin(user_id)`: the state each request checks (status,
  token version, forced password change) and the email, for Super Admin rows
  only;
- `auth_set_platform_admin_password(user_id, hash)`: a Super Admin's password
  change, which also ends the forced change and every session's access token;
- `auth_bootstrap_platform_admin(email, hash)`: creates the first Super Admin,
  and only while none exists, so the platform role cannot mint more.

`users.password_change_required` marks the bootstrap password as temporary
(API §12: forced change on first login). Only Super Admin rows may set it.

Platform events (Super Admin sign-in, password change) are audited with no
organisation. Only the platform role sees or writes those rows (DATABASE §8.3).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17
"""

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | None = None
depends_on: str | None = None

STATE = "auth_platform_admin(uuid)"
SETTER = "auth_set_platform_admin_password(uuid, text)"
BOOTSTRAP = "auth_bootstrap_platform_admin(citext, text)"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE users ADD COLUMN password_change_required boolean NOT NULL DEFAULT false"
    )
    op.execute("""
        ALTER TABLE users ADD CONSTRAINT ck_users_password_change_required
        CHECK (NOT password_change_required OR is_platform_admin)
    """)

    # The same definer conventions as migration 0004: fixed search path, qualified names.
    op.execute("""
        CREATE FUNCTION auth_platform_admin(p_user_id uuid)
        RETURNS TABLE (email citext, status text, token_version integer,
                       password_change_required boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT u.email, u.status, u.token_version, u.password_change_required
            FROM public.users u
            WHERE u.id = p_user_id AND u.is_platform_admin
        $$
    """)
    op.execute("""
        CREATE FUNCTION auth_set_platform_admin_password(p_user_id uuid, p_password_hash text)
        RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            WITH changed AS (
                UPDATE public.users
                SET password_hash = p_password_hash,
                    password_change_required = false,
                    token_version = token_version + 1
                WHERE id = p_user_id AND is_platform_admin AND status = 'active'
                RETURNING id
            )
            SELECT EXISTS (SELECT 1 FROM changed)
        $$
    """)
    op.execute("""
        CREATE FUNCTION auth_bootstrap_platform_admin(p_email citext, p_password_hash text)
        RETURNS uuid
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            INSERT INTO public.users
                (email, password_hash, status, is_platform_admin, password_change_required)
            SELECT p_email, p_password_hash, 'active', true, true
            WHERE NOT EXISTS (SELECT 1 FROM public.users WHERE is_platform_admin)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
        $$
    """)
    for signature in (STATE, SETTER, BOOTSTRAP):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {STATE} TO hrflow_app")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SETTER} TO hrflow_app")
    op.execute(f"GRANT EXECUTE ON FUNCTION {BOOTSTRAP} TO hrflow_platform")

    # DATABASE §8.3: platform events have no organisation and only the platform role
    # reads or writes them. Append-only, like every audit row.
    op.execute("""
        CREATE POLICY platform_events ON audit_logs TO hrflow_platform
        USING (organisation_id IS NULL) WITH CHECK (organisation_id IS NULL)
    """)
    op.execute("GRANT SELECT, INSERT ON audit_logs TO hrflow_platform")


def downgrade() -> None:
    op.execute("REVOKE SELECT, INSERT ON audit_logs FROM hrflow_platform")
    op.execute("DROP POLICY platform_events ON audit_logs")
    for signature in (BOOTSTRAP, SETTER, STATE):
        op.execute(f"DROP FUNCTION {signature}")
    op.execute("ALTER TABLE users DROP CONSTRAINT ck_users_password_change_required")
    op.execute("ALTER TABLE users DROP COLUMN password_change_required")
