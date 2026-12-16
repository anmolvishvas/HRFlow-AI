"""Auth tokens, privacy acknowledgements and pre-tenant auth functions.

Phase 3 (DATABASE §5.1, §8.4, §8.5; ARCHITECTURE §7.1).

- `refresh_tokens` and `user_tokens` are never reached by the app role directly
  (DATABASE §8.4). RLS is forced with no app policy and the app has no grant.
  Login, refresh, invites and resets happen before a tenant context exists, so the
  app reads and writes them only through the narrow SECURITY DEFINER functions
  below. Each function does one atomic step; the rules stay in the auth service.
- The functions run as `hrflow_owner`. FORCE ROW LEVEL SECURITY binds the owner
  too, so each table they touch gets an `auth_definer` policy for that role only.
  The owner role is used only by migrations at runtime, so this widens nothing.
- `privacy_acknowledgements` is an ordinary tenant table, append-only (DB-10).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16
"""

from alembic import op

from migrations.helpers import APPEND_ONLY, enable_tenant_rls, grant_app

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None

# Function signatures, used for grants and the downgrade.
AUTH_FUNCTIONS = (
    "auth_user_by_email(citext)",
    "auth_refresh_token(bytea)",
    "auth_issue_refresh_token(uuid, bytea, timestamptz, text)",
    "auth_rotate_refresh_token(uuid, bytea, timestamptz, text)",
    "auth_revoke_refresh_family(uuid)",
    "auth_revoke_user_refresh_tokens(uuid)",
    "auth_user_token(bytea, text)",
    "auth_issue_user_token(uuid, text, bytea, timestamptz, uuid)",
    "auth_consume_user_token(bytea, text)",
)


def _owner_policy(table: str) -> None:
    op.execute(f"""
        CREATE POLICY auth_definer ON {table} TO hrflow_owner
        USING (true) WITH CHECK (true)
    """)


def _create_tables() -> None:
    # FR-AUTH-02/03. organisation_id is NULL only for Super Admin sessions. The
    # composite key keeps a tenant token on its own organisation's user; the plain
    # key also covers Super Admin rows, where the composite key is not checked.
    op.execute("""
        CREATE TABLE refresh_tokens (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid,
            user_id uuid NOT NULL,
            family_id uuid NOT NULL,
            token_hash bytea NOT NULL,
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            replaced_by_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            user_agent text,
            CONSTRAINT pk_refresh_tokens PRIMARY KEY (id),
            CONSTRAINT uq_refresh_tokens_token_hash UNIQUE (token_hash),
            CONSTRAINT fk_refresh_tokens_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_refresh_tokens_user FOREIGN KEY (user_id) REFERENCES users (id),
            CONSTRAINT fk_refresh_tokens_tenant_user FOREIGN KEY (organisation_id, user_id)
                REFERENCES users (organisation_id, id),
            CONSTRAINT fk_refresh_tokens_replaced_by FOREIGN KEY (replaced_by_id)
                REFERENCES refresh_tokens (id),
            CONSTRAINT ck_refresh_tokens_token_hash CHECK (octet_length(token_hash) = 32),
            CONSTRAINT ck_refresh_tokens_user_agent CHECK (char_length(user_agent) <= 300)
        )
    """)
    op.execute("CREATE INDEX ix_refresh_tokens_family_id ON refresh_tokens (family_id)")
    op.execute("CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens (user_id)")

    # FR-AUTH-04/05. Invites and password resets; the token itself is never stored.
    op.execute("""
        CREATE TABLE user_tokens (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            user_id uuid NOT NULL,
            purpose text NOT NULL,
            token_hash bytea NOT NULL,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            created_by uuid,
            CONSTRAINT pk_user_tokens PRIMARY KEY (id),
            CONSTRAINT uq_user_tokens_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT uq_user_tokens_token_hash UNIQUE (token_hash),
            CONSTRAINT fk_user_tokens_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_user_tokens_user FOREIGN KEY (organisation_id, user_id)
                REFERENCES users (organisation_id, id),
            CONSTRAINT fk_user_tokens_created_by FOREIGN KEY (organisation_id, created_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_user_tokens_purpose CHECK (purpose IN ('invite', 'password_reset')),
            CONSTRAINT ck_user_tokens_token_hash CHECK (octet_length(token_hash) = 32)
        )
    """)
    op.execute("CREATE INDEX ix_user_tokens_organisation_id ON user_tokens (organisation_id)")
    op.execute("CREATE INDEX ix_user_tokens_user_id ON user_tokens (user_id)")

    # FR-CMP-01. A record of consent, so rows are only added (DB-10).
    op.execute("""
        CREATE TABLE privacy_acknowledgements (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            user_id uuid NOT NULL,
            notice_version text NOT NULL,
            acknowledged_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_privacy_acknowledgements PRIMARY KEY (id),
            CONSTRAINT uq_privacy_acknowledgements_organisation_id_id
                UNIQUE (organisation_id, id),
            CONSTRAINT uq_privacy_acknowledgements_user_id_notice_version
                UNIQUE (user_id, notice_version),
            CONSTRAINT fk_privacy_acknowledgements_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_privacy_acknowledgements_user FOREIGN KEY (organisation_id, user_id)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_privacy_acknowledgements_notice_version
                CHECK (char_length(notice_version) BETWEEN 1 AND 40)
        )
    """)
    op.execute("""
        CREATE INDEX ix_privacy_acknowledgements_organisation_id
        ON privacy_acknowledgements (organisation_id)
    """)


# Every function below is SECURITY DEFINER with a fixed search path: system catalogue
# first, then the application schema (only the owner can create objects in it), the
# temp schema last. Table names are schema-qualified as well.
def _create_user_and_refresh_functions() -> None:
    # Login lookup (DATABASE §8.5): only the fields login needs.
    op.execute("""
        CREATE FUNCTION auth_user_by_email(p_email citext)
        RETURNS TABLE (id uuid, organisation_id uuid, password_hash text, status text,
                       token_version integer, is_platform_admin boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT u.id, u.organisation_id, u.password_hash, u.status, u.token_version,
                   u.is_platform_admin
            FROM public.users u
            WHERE u.email = p_email
        $$
    """)

    # Refresh lookup, including revoked rows so the service can detect reuse.
    op.execute("""
        CREATE FUNCTION auth_refresh_token(p_token_hash bytea)
        RETURNS TABLE (id uuid, organisation_id uuid, user_id uuid, family_id uuid,
                       expires_at timestamptz, revoked_at timestamptz, replaced_by_id uuid,
                       user_status text, user_token_version integer)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT t.id, t.organisation_id, t.user_id, t.family_id, t.expires_at,
                   t.revoked_at, t.replaced_by_id, u.status, u.token_version
            FROM public.refresh_tokens t
            JOIN public.users u ON u.id = t.user_id
            WHERE t.token_hash = p_token_hash
        $$
    """)

    # Login: start a new token family. The organisation comes from the user row,
    # never from the caller. Returns NULL if the user does not exist.
    op.execute("""
        CREATE FUNCTION auth_issue_refresh_token(
            p_user_id uuid, p_token_hash bytea, p_expires_at timestamptz, p_user_agent text
        )
        RETURNS uuid
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            INSERT INTO public.refresh_tokens
                (organisation_id, user_id, family_id, token_hash, expires_at, user_agent)
            SELECT u.organisation_id, u.id, gen_random_uuid(), p_token_hash, p_expires_at,
                   left(p_user_agent, 300)
            FROM public.users u
            WHERE u.id = p_user_id
            RETURNING id
        $$
    """)

    # Rotation: replace a live token with a new one in the same family, atomically.
    # Returns NULL if the old token is already revoked or expired (including when a
    # concurrent request rotated it first); the service treats that as reuse.
    op.execute("""
        CREATE FUNCTION auth_rotate_refresh_token(
            p_old_id uuid, p_token_hash bytea, p_expires_at timestamptz, p_user_agent text
        )
        RETURNS uuid
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
        DECLARE
            v_old public.refresh_tokens%ROWTYPE;
            v_new_id uuid;
        BEGIN
            SELECT * INTO v_old FROM public.refresh_tokens
            WHERE id = p_old_id AND revoked_at IS NULL AND expires_at > now()
            FOR UPDATE;
            IF NOT FOUND THEN
                RETURN NULL;
            END IF;
            INSERT INTO public.refresh_tokens
                (organisation_id, user_id, family_id, token_hash, expires_at, user_agent)
            VALUES (v_old.organisation_id, v_old.user_id, v_old.family_id, p_token_hash,
                    p_expires_at, left(p_user_agent, 300))
            RETURNING id INTO v_new_id;
            UPDATE public.refresh_tokens SET revoked_at = now(), replaced_by_id = v_new_id
            WHERE id = p_old_id;
            RETURN v_new_id;
        END
        $$
    """)

    # Logout and reuse detection end one login (FR-AUTH-03); password changes and
    # deactivation end all of a user's sessions. Both return the number revoked.
    op.execute("""
        CREATE FUNCTION auth_revoke_refresh_family(p_family_id uuid)
        RETURNS integer
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            WITH revoked AS (
                UPDATE public.refresh_tokens SET revoked_at = now()
                WHERE family_id = p_family_id AND revoked_at IS NULL
                RETURNING 1
            )
            SELECT count(*)::integer FROM revoked
        $$
    """)
    op.execute("""
        CREATE FUNCTION auth_revoke_user_refresh_tokens(p_user_id uuid)
        RETURNS integer
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            WITH revoked AS (
                UPDATE public.refresh_tokens SET revoked_at = now()
                WHERE user_id = p_user_id AND revoked_at IS NULL
                RETURNING 1
            )
            SELECT count(*)::integer FROM revoked
        $$
    """)


def _create_user_token_functions() -> None:
    # Validate an invite or reset link without using it (GET /auth/invites/{token}).
    op.execute("""
        CREATE FUNCTION auth_user_token(p_token_hash bytea, p_purpose text)
        RETURNS TABLE (id uuid, organisation_id uuid, user_id uuid, expires_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT t.id, t.organisation_id, t.user_id, t.expires_at
            FROM public.user_tokens t
            WHERE t.token_hash = p_token_hash AND t.purpose = p_purpose
              AND t.used_at IS NULL AND t.expires_at > now()
        $$
    """)

    # Issue an invite or reset token. The user's earlier unused tokens for the same
    # purpose stop working, so only the latest link is valid (DB-10). Returns NULL
    # for an unknown user or a Super Admin (who has no organisation).
    op.execute("""
        CREATE FUNCTION auth_issue_user_token(
            p_user_id uuid, p_purpose text, p_token_hash bytea, p_expires_at timestamptz,
            p_created_by uuid
        )
        RETURNS uuid
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            UPDATE public.user_tokens SET used_at = now(), updated_at = now()
            WHERE user_id = p_user_id AND purpose = p_purpose AND used_at IS NULL;

            INSERT INTO public.user_tokens
                (organisation_id, user_id, purpose, token_hash, expires_at, created_by)
            SELECT u.organisation_id, u.id, p_purpose, p_token_hash, p_expires_at,
                   p_created_by
            FROM public.users u
            WHERE u.id = p_user_id AND u.organisation_id IS NOT NULL
            RETURNING id;
        $$
    """)

    # Use a token exactly once: validate and mark used in one statement, so two
    # concurrent requests cannot both succeed.
    op.execute("""
        CREATE FUNCTION auth_consume_user_token(p_token_hash bytea, p_purpose text)
        RETURNS TABLE (id uuid, organisation_id uuid, user_id uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            UPDATE public.user_tokens t SET used_at = now(), updated_at = now()
            WHERE t.token_hash = p_token_hash AND t.purpose = p_purpose
              AND t.used_at IS NULL AND t.expires_at > now()
            RETURNING t.id, t.organisation_id, t.user_id
        $$
    """)


def upgrade() -> None:
    _create_tables()

    for table in ("refresh_tokens", "user_tokens"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for table in ("users", "refresh_tokens", "user_tokens"):
        _owner_policy(table)

    enable_tenant_rls("privacy_acknowledgements")
    grant_app("privacy_acknowledgements", APPEND_ONLY)

    _create_user_and_refresh_functions()
    _create_user_token_functions()
    for signature in AUTH_FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO hrflow_app")


def downgrade() -> None:
    for signature in reversed(AUTH_FUNCTIONS):
        op.execute(f"DROP FUNCTION {signature}")
    op.execute("DROP POLICY auth_definer ON users")
    op.execute("DROP TABLE privacy_acknowledgements")
    op.execute("DROP TABLE user_tokens")
    op.execute("DROP TABLE refresh_tokens")
