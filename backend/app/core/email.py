"""Email outbox writer (ARCHITECTURE §5, FR-NOT-02; API §9.4).

Services never send email from a request. They call `queue_email` inside the
transaction that makes the change the email is about, so the email exists only
if the change commits. The worker's sender delivers pending rows and retries
failures.

Template parameters are a Pydantic model per template, stored as JSON. They must
hold no Restricted data and no salary figures (API §9.4, DATABASE §9.1).
"""

import uuid
from enum import StrEnum

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext


class EmailTemplate(StrEnum):
    """Matches the CHECK on `email_outbox.template` (DATABASE §5.15)."""

    INVITE = "invite"
    PASSWORD_RESET = "password_reset"  # noqa: S105 - a template name, not a password
    APPROVAL_REQUEST = "approval_request"
    DECISION = "decision"
    PAYSLIP_PUBLISHED = "payslip_published"
    WELCOME = "welcome"


_INSERT = text("""
    INSERT INTO email_outbox (organisation_id, to_email, template, template_params)
    VALUES (:organisation_id, :to_email, :template, CAST(:params AS jsonb))
    RETURNING id
""")


async def queue_email(
    session: AsyncSession,
    context: TenantContext,
    *,
    to_email: str,
    template: EmailTemplate,
    params: BaseModel,
) -> uuid.UUID:
    """Add an email to the outbox in the caller's transaction; return its ID.

    The row starts `pending` and due now. Sending happens in the worker.
    """
    outbox_id: uuid.UUID = (
        await session.execute(
            _INSERT,
            {
                "organisation_id": context.organisation_id,
                "to_email": to_email,
                "template": template.value,
                "params": params.model_dump_json(),
            },
        )
    ).scalar_one()
    return outbox_id
