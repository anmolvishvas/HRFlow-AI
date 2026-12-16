"""Cross-tenant lookup of stranded queued jobs, for the worker's sweep.

Phase 3 (API §13; DATABASE §8.5; decision DB-11).

A service commits its `background_jobs` row and dispatches it to the queue after
the commit. If that dispatch fails (Redis down), the row stays `queued` and
nothing will run it. A periodic sweep in the worker re-dispatches such rows. It
runs for no tenant, but RLS hides every row without a tenant context, so it
reads them through one narrow SECURITY DEFINER function:

- it returns only the job and organisation IDs, the payload the queue needs;
- only for `queued` tenant jobs older than the given age, oldest first, capped;
- it runs as `hrflow_owner`, which FORCE ROW LEVEL SECURITY binds too, so
  `background_jobs` gets a `jobs_definer` policy for that role, SELECT only.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16
"""

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None

SIGNATURE = "jobs_stale_queued(interval, integer)"


def upgrade() -> None:
    op.execute("""
        CREATE POLICY jobs_definer ON background_jobs FOR SELECT TO hrflow_owner
        USING (true)
    """)
    # Same hardening as the auth functions (migration 0004): fixed search path and
    # schema-qualified table names.
    op.execute("""
        CREATE FUNCTION jobs_stale_queued(p_older_than interval, p_limit integer)
        RETURNS TABLE (id uuid, organisation_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT j.id, j.organisation_id
            FROM public.background_jobs j
            WHERE j.status = 'queued'
              AND j.organisation_id IS NOT NULL
              AND j.created_at < now() - p_older_than
            ORDER BY j.created_at
            LIMIT p_limit
        $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO hrflow_app")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.execute("DROP POLICY jobs_definer ON background_jobs")
