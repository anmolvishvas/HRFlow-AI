"""Tenant overview for the Super Admin console, and rollback of a failed create.

Phase 3 (DATABASE §7, §8.1, §8.3; decision DB-15).

- `platform.v_tenant_overview`: one row per organisation with its status and user
  counts, and nothing personal. The platform role reads it; it has no grant on
  `users`. The view runs as its owner, which reaches `users` through the
  `auth_definer` policy and `organisations` through a new SELECT-only
  `overview_definer` policy. AI usage joins it once `llm_call_logs` exists.
- `DELETE` on `organisations` for the platform role: creating a tenant writes the
  organisation (platform role) and then its first Org Admin invite (app role), in
  two transactions. If the second fails, the service deletes the new, still empty
  organisation; the foreign keys refuse to delete any organisation that holds rows.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17
"""

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("""
        CREATE POLICY overview_definer ON organisations FOR SELECT TO hrflow_owner
        USING (true)
    """)
    op.execute("CREATE SCHEMA platform")
    op.execute("""
        CREATE VIEW platform.v_tenant_overview AS
        SELECT o.id, o.name, o.slug, o.status, o.created_at, o.updated_at,
               count(u.id) FILTER (WHERE u.status = 'active') AS active_users,
               count(u.id) FILTER (WHERE u.status = 'invited') AS invited_users
        FROM public.organisations o
        LEFT JOIN public.users u ON u.organisation_id = o.id
        GROUP BY o.id
    """)
    op.execute("REVOKE ALL ON SCHEMA platform FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA platform TO hrflow_platform")
    op.execute("GRANT SELECT ON platform.v_tenant_overview TO hrflow_platform")
    op.execute("GRANT DELETE ON organisations TO hrflow_platform")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON organisations FROM hrflow_platform")
    op.execute("DROP VIEW platform.v_tenant_overview")
    op.execute("DROP SCHEMA platform")
    op.execute("DROP POLICY overview_definer ON organisations")
