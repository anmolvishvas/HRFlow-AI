"""Audit log and background jobs.

Baseline step 2, second part (DATABASE §5.15, §10, §11.1). `audit_logs` is
append-only: the app role may insert and read, never update or delete
(FR-AUD-03, DATABASE §8.1). Platform-level rows (organisation_id NULL) are
invisible to tenants; the platform role's access to them arrives with the
platform module.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16
"""

from alembic import op

from migrations.helpers import APPEND_ONLY, enable_tenant_rls, grant_app

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # FR-AUD-01/02/03. `changes` holds {field: {old, new}} or {field: "changed"} for
    # sensitive fields; it never holds a sensitive value (ARCHITECTURE §4.4).
    op.execute("""
        CREATE TABLE audit_logs (
            id bigint GENERATED ALWAYS AS IDENTITY,
            organisation_id uuid,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            actor_user_id uuid,
            actor_roles text[] NOT NULL,
            source text NOT NULL,
            action text NOT NULL,
            entity_type text NOT NULL,
            entity_id text,
            outcome text NOT NULL,
            changes jsonb,
            proposed_action_id uuid,
            request_id text,
            ip_address inet,
            user_agent text,
            CONSTRAINT pk_audit_logs PRIMARY KEY (id),
            CONSTRAINT fk_audit_logs_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_audit_logs_actor FOREIGN KEY (organisation_id, actor_user_id)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_audit_logs_source
                CHECK (source IN ('human', 'agent_proposal', 'system', 'automation')),
            CONSTRAINT ck_audit_logs_outcome CHECK (outcome IN ('success', 'denied', 'failed'))
        )
    """)
    # Audit viewer filters (DATABASE §10, FR-AUD-02).
    op.execute("""
        CREATE INDEX ix_audit_logs_organisation_id_occurred_at
        ON audit_logs (organisation_id, occurred_at DESC)
    """)
    op.execute("""
        CREATE INDEX ix_audit_logs_organisation_id_entity
        ON audit_logs (organisation_id, entity_type, entity_id)
    """)
    op.execute("""
        CREATE INDEX ix_audit_logs_organisation_id_actor_occurred_at
        ON audit_logs (organisation_id, actor_user_id, occurred_at DESC)
    """)

    # ARCHITECTURE §10.9: job status shown in the UI. Results hold references only.
    op.execute("""
        CREATE TABLE background_jobs (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid,
            job_type text NOT NULL,
            idempotency_key text NOT NULL,
            subject_type text,
            subject_id uuid,
            status text NOT NULL DEFAULT 'queued',
            attempts smallint NOT NULL DEFAULT 0,
            result jsonb,
            error text,
            enqueued_by uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            started_at timestamptz,
            finished_at timestamptz,
            CONSTRAINT pk_background_jobs PRIMARY KEY (id),
            CONSTRAINT uq_background_jobs_idempotency_key UNIQUE (idempotency_key),
            CONSTRAINT fk_background_jobs_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT fk_background_jobs_enqueued_by FOREIGN KEY (organisation_id, enqueued_by)
                REFERENCES users (organisation_id, id),
            CONSTRAINT ck_background_jobs_status
                CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
            CONSTRAINT ck_background_jobs_attempts CHECK (attempts >= 0)
        )
    """)
    op.execute(
        "CREATE INDEX ix_background_jobs_organisation_id ON background_jobs (organisation_id)"
    )

    enable_tenant_rls("audit_logs")
    grant_app("audit_logs", APPEND_ONLY)
    enable_tenant_rls("background_jobs")
    grant_app("background_jobs")


def downgrade() -> None:
    op.execute("DROP TABLE background_jobs")
    op.execute("DROP TABLE audit_logs")
