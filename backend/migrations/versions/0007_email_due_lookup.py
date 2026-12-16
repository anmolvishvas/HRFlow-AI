"""Cross-tenant lookup of emails due for sending, for the worker's sender.

Phase 3 (API §9.4; DATABASE §8.5; decision DB-13).

The sender runs for no tenant, and RLS hides every outbox row without a tenant
context. As for the job sweep (DB-11), it finds due rows through one narrow
SECURITY DEFINER function, then claims and sends each row in its own
organisation's tenant context:

- it returns only the outbox and organisation IDs;
- only for rows `pending` or `sending` whose `next_attempt_at` has passed (a
  `sending` row whose lease ran out was interrupted mid-send) and that have
  attempts left, oldest first, capped;
- it reads through a SELECT-only `email_definer` owner policy on `email_outbox`.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16
"""

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | None = None
depends_on: str | None = None

SIGNATURE = "email_due_outbox(integer)"


def upgrade() -> None:
    op.execute("""
        CREATE POLICY email_definer ON email_outbox FOR SELECT TO hrflow_owner
        USING (true)
    """)
    op.execute("""
        CREATE FUNCTION email_due_outbox(p_limit integer)
        RETURNS TABLE (id uuid, organisation_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT e.id, e.organisation_id
            FROM public.email_outbox e
            WHERE e.status IN ('pending', 'sending')
              AND e.next_attempt_at <= now()
              AND e.attempts < 5
            ORDER BY e.next_attempt_at
            LIMIT p_limit
        $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO hrflow_app")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.execute("DROP POLICY email_definer ON email_outbox")
