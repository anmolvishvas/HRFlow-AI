"""Email outbox: writer and SMTP sender (ARCHITECTURE §5, FR-NOT-02; API §9.4).

Services never send email from a request. They call `queue_email` inside the
transaction that makes the change the email is about, so the email exists only
if the change commits, then may call `nudge_sender` after the commit so it goes
out at once instead of at the next 30-second run.

The worker's `send_due` finds due rows across organisations (DB-13), then claims,
renders and sends each in its own organisation's tenant context. Delivery is
at-least-once; the stable Message-ID lets mail clients drop a duplicate.

Template parameters are a Pydantic model per template, stored as JSON. They must
hold no Restricted data and no salary figures (API §9.4, DATABASE §9.1), and are
cleared once the email is sent or has finally failed (API-12).
"""

import asyncio
import smtplib
import ssl
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, parseaddr
from enum import StrEnum

import structlog
from pydantic import BaseModel
from redis.exceptions import RedisError
from saq.queue import Queue
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, SmtpSecurity
from app.core.db import Database
from app.core.tenancy import TenantContext

# API §9.4 as clarified by API-11: at most 5 attempts, waiting 1, 5, 15 and 60
# minutes between them.
MAX_ATTEMPTS = 5
RETRY_DELAYS = tuple(timedelta(minutes=m) for m in (1, 5, 15, 60))
# A claimed row is leased: if the worker stops mid-send, the row is due again after
# the lease, and the interrupted try counts as an attempt.
SEND_LEASE = timedelta(minutes=5)
SEND_BATCH = 50
SMTP_TIMEOUT_S = 15

SENDER_JOB = "send_email_outbox"
# ARCHITECTURE §10.9: every 30 s (croniter's optional seconds field comes last).
SENDER_CRON = "* * * * * */30"

TEMPLATE_UNAVAILABLE = "This email template is not available."
INVALID_PARAMS = "The email's parameters are invalid."

_log = structlog.get_logger("email")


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


# --- Sender ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenderedEmail:
    subject: str
    text: str


# A renderer validates its template's parameters (raising ValueError if they are
# invalid) and returns the message. Plain text only.
Renderer = Callable[[dict[str, object]], RenderedEmail]

# template -> renderer. Each feature adds its templates with the feature (3g adds
# invite and password_reset).
RENDERERS: Mapping[EmailTemplate, Renderer] = {}


class _PermanentFailure(Exception):
    """A failure that retrying cannot fix. Its message is safe to store."""


async def nudge_sender(queue: Queue) -> None:
    """Ask the worker to send now. Call after the commit; the 30-second run is the
    fallback, so a Redis failure is logged, not raised."""
    try:
        await queue.enqueue(SENDER_JOB, key=SENDER_JOB)
    except (RedisError, OSError) as exc:
        _log.warning("email_nudge_failed", exc_type=type(exc).__name__)


# DB-13: the only cross-tenant read of the outbox; it returns IDs only.
_DUE = text("SELECT id, organisation_id FROM email_due_outbox(:limit)")
# The claim counts as an attempt and takes the lease, so only one sender sends a row.
_CLAIM = text("""
    UPDATE email_outbox
    SET status = 'sending', attempts = attempts + 1, next_attempt_at = now() + :lease,
        updated_at = now()
    WHERE id = :id AND status IN ('pending', 'sending') AND next_attempt_at <= now()
      AND attempts < :max_attempts
    RETURNING to_email, template, template_params, attempts
""")
_SENT = text("""
    UPDATE email_outbox
    SET status = 'sent', sent_at = now(), last_error = NULL, template_params = '{}',
        updated_at = now()
    WHERE id = :id AND status = 'sending'
""")
_RETRY = text("""
    UPDATE email_outbox
    SET status = 'pending', last_error = :error, next_attempt_at = now() + :delay,
        updated_at = now()
    WHERE id = :id AND status = 'sending'
""")
_FAILED = text("""
    UPDATE email_outbox
    SET status = 'failed', last_error = :error, template_params = '{}', updated_at = now()
    WHERE id = :id AND status = 'sending'
""")


async def send_due(
    db: Database, settings: Settings, renderers: Mapping[EmailTemplate, Renderer] | None = None
) -> int:
    """Send every due outbox row (at most SEND_BATCH); return how many were sent.

    `renderers` defaults to the registry, RENDERERS.
    """
    renderers = RENDERERS if renderers is None else renderers
    async with db.pre_tenant_transaction() as session:
        rows = (await session.execute(_DUE, {"limit": SEND_BATCH})).all()
    sent = 0
    for row in rows:
        if await _deliver(db, settings, renderers, row.id, row.organisation_id):
            sent += 1
    return sent


async def _deliver(
    db: Database,
    settings: Settings,
    renderers: Mapping[EmailTemplate, Renderer],
    outbox_id: uuid.UUID,
    organisation_id: uuid.UUID,
) -> bool:
    context = TenantContext(organisation_id=organisation_id)
    params = {"id": outbox_id, "lease": SEND_LEASE, "max_attempts": MAX_ATTEMPTS}
    async with db.transaction(context) as session:
        claimed = (await session.execute(_CLAIM, params)).one_or_none()
    if claimed is None:
        return False  # another sender took it, or it is no longer due

    try:
        renderer = renderers.get(EmailTemplate(claimed.template))
        if renderer is None:
            raise _PermanentFailure(TEMPLATE_UNAVAILABLE)
        try:
            rendered = renderer(claimed.template_params)
        except ValueError as exc:
            raise _PermanentFailure(INVALID_PARAMS) from exc
        message = build_message(settings, outbox_id, claimed.to_email, rendered)
        await asyncio.to_thread(_smtp_send, settings, message)
    except (_PermanentFailure, smtplib.SMTPException, OSError) as exc:
        await _record_failure(db, context, outbox_id, claimed.attempts, exc)
        return False

    async with db.transaction(context) as session:
        await session.execute(_SENT, {"id": outbox_id})
    _log.info("email_sent", outbox_id=str(outbox_id), attempt=claimed.attempts)
    return True


async def _record_failure(
    db: Database, context: TenantContext, outbox_id: uuid.UUID, attempt: int, exc: Exception
) -> None:
    error = failure_summary(exc)
    final = is_permanent_failure(exc) or attempt >= MAX_ATTEMPTS
    async with db.transaction(context) as session:
        if final:
            await session.execute(_FAILED, {"id": outbox_id, "error": error})
        else:
            delay = RETRY_DELAYS[attempt - 1]
            await session.execute(_RETRY, {"id": outbox_id, "error": error, "delay": delay})
    # The recipient and the server's reply text are never logged (AGENTS §8.2).
    _log.warning(
        "email_failed", outbox_id=str(outbox_id), attempt=attempt, final=final, error=error
    )


def is_permanent_failure(exc: Exception) -> bool:
    if isinstance(exc, _PermanentFailure | smtplib.SMTPRecipientsRefused):
        return True
    return isinstance(exc, smtplib.SMTPResponseException) and exc.smtp_code >= 500


def failure_summary(exc: Exception) -> str:
    """A summary safe to show in the email log: no addresses, no server reply text."""
    if isinstance(exc, _PermanentFailure):
        return str(exc)
    if isinstance(exc, smtplib.SMTPResponseException):
        return f"SMTP server replied {exc.smtp_code}."
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "SMTP server refused the recipient."
    return f"Could not deliver ({type(exc).__name__})."


def build_message(
    settings: Settings, outbox_id: uuid.UUID, to_email: str, rendered: RenderedEmail
) -> EmailMessage:
    """The message for one outbox row. The SMTP policy rejects line breaks in
    headers, so no header can be injected through a recipient or subject."""
    message = EmailMessage(policy=policy.SMTP)
    domain = parseaddr(settings.email_from)[1].rpartition("@")[2] or "hrflow.local"
    message["Message-ID"] = f"<{outbox_id}@{domain}>"
    message["Date"] = format_datetime(datetime.now(UTC))
    message["From"] = settings.email_from
    message["To"] = to_email
    message["Subject"] = rendered.subject
    message.set_content(rendered.text)
    return message


def _smtp_send(settings: Settings, message: EmailMessage) -> None:
    """Blocking SMTP delivery; runs in a thread."""
    host, port = settings.smtp_host, settings.smtp_port
    client: smtplib.SMTP
    if settings.smtp_security is SmtpSecurity.TLS:
        client = smtplib.SMTP_SSL(
            host, port, timeout=SMTP_TIMEOUT_S, context=ssl.create_default_context()
        )
    else:
        client = smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_S)
    with client:
        if settings.smtp_security is SmtpSecurity.STARTTLS:
            client.starttls(context=ssl.create_default_context())
        if settings.smtp_username and settings.smtp_password:
            client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        client.send_message(message)
