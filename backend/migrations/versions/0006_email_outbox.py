"""Email outbox (transactional outbox for email).

Phase 3 (DATABASE §5.15, FR-NOT-02; ARCHITECTURE §5; API §9.4).

Services write a row in the same transaction as the change the email is about,
so an email is never lost or sent for a change that rolled back. The worker sends
pending rows later. Rows are delivery records, so the table has no foreign keys
besides its organisation (DATABASE §4).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

from alembic import op

from migrations.helpers import add_updated_at_trigger, enable_tenant_rls, grant_app

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE email_outbox (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            to_email citext NOT NULL,
            template text NOT NULL,
            template_params jsonb NOT NULL,
            status text NOT NULL DEFAULT 'pending',
            attempts smallint NOT NULL DEFAULT 0,
            next_attempt_at timestamptz NOT NULL DEFAULT now(),
            last_error text,
            sent_at timestamptz,
            CONSTRAINT pk_email_outbox PRIMARY KEY (id),
            CONSTRAINT uq_email_outbox_organisation_id_id UNIQUE (organisation_id, id),
            CONSTRAINT fk_email_outbox_organisation FOREIGN KEY (organisation_id)
                REFERENCES organisations (id),
            CONSTRAINT ck_email_outbox_template CHECK (template IN (
                'invite', 'password_reset', 'approval_request', 'decision',
                'payslip_published', 'welcome'
            )),
            CONSTRAINT ck_email_outbox_template_params
                CHECK (jsonb_typeof(template_params) = 'object'),
            CONSTRAINT ck_email_outbox_status
                CHECK (status IN ('pending', 'sending', 'sent', 'failed')),
            CONSTRAINT ck_email_outbox_attempts CHECK (attempts BETWEEN 0 AND 5),
            CONSTRAINT ck_email_outbox_sent_at CHECK ((status = 'sent') = (sent_at IS NOT NULL))
        )
    """)
    op.execute("CREATE INDEX ix_email_outbox_organisation_id ON email_outbox (organisation_id)")
    # Sender poll (DATABASE §10).
    op.execute("""
        CREATE INDEX ix_email_outbox_next_attempt_at ON email_outbox (next_attempt_at)
        WHERE status = 'pending'
    """)
    add_updated_at_trigger("email_outbox")
    enable_tenant_rls("email_outbox")
    grant_app("email_outbox")


def downgrade() -> None:
    op.execute("DROP TABLE email_outbox")
