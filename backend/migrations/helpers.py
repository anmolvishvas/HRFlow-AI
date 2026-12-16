"""Helpers every migration uses for tenant tables (DATABASE §2.1, §8.2, §11.1).

A migration that creates a tenant table must, in the same migration, enable and
force RLS with the `tenant_isolation` policy and grant the app role its rights.
"""

from alembic import op

FULL_DML = "SELECT, INSERT, UPDATE, DELETE"
# Append-only tables (DATABASE §8.1): the app may only add and read rows.
APPEND_ONLY = "SELECT, INSERT"


def enable_tenant_rls(table: str) -> None:
    """Enable and force RLS with the standard tenant policy (DATABASE §8.2)."""
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY tenant_isolation ON {table} TO hrflow_app
        USING (organisation_id = app_current_org())
        WITH CHECK (organisation_id = app_current_org())
    """)


def grant_app(table: str, privileges: str = FULL_DML) -> None:
    op.execute(f"GRANT {privileges} ON {table} TO hrflow_app")


def add_updated_at_trigger(table: str) -> None:
    op.execute(f"""
        CREATE TRIGGER trg_set_updated_at BEFORE UPDATE ON {table}
        FOR EACH ROW EXECUTE FUNCTION set_updated_at()
    """)
