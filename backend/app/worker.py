"""Background worker (ARCHITECTURE §3, §10.9). Run with `saq app.worker.settings`.

Every job goes through one SAQ function, `run_job`, which:

1. claims the `background_jobs` row in the job's tenant context (from the payload,
   never from client input; AGENTS §7.1);
2. runs the handler registered for the job type;
3. records success, or a safe error summary. A failed attempt is retried with
   backoff up to `MAX_ATTEMPTS`, then the job is `failed` (ARCHITECTURE §10.9).
"""

import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

import structlog
from saq.job import CronJob
from saq.types import Context, SettingsDict

from app.core import email, jobs
from app.core.config import Settings, get_settings
from app.core.db import Database, create_database
from app.core.email import EmailTemplate, Renderer
from app.core.jobs import ClaimedJob, JobFailed
from app.core.logging import configure_logging
from app.core.tenancy import TenantContext
from app.modules.auth import service as auth_service


@dataclass(frozen=True, slots=True)
class WorkerDeps:
    db: Database
    settings: Settings


# A handler does the job's work and returns references for `background_jobs.result`
# (IDs and counts only), or None.
JobHandler = Callable[[WorkerDeps, ClaimedJob], Awaitable[Mapping[str, str] | None]]

# job_type -> handler. Modules add their jobs here as they arrive (ARCHITECTURE §10.9).
HANDLERS: Mapping[str, JobHandler] = {}

# template -> renderer. Modules add their email templates here as they arrive.
EMAIL_RENDERERS: Mapping[EmailTemplate, Renderer] = {
    EmailTemplate.INVITE: auth_service.render_invite,
    EmailTemplate.PASSWORD_RESET: auth_service.render_password_reset,
}

UNKNOWN_JOB_TYPE = "This job type is not available."

_log = structlog.get_logger("worker")


async def run_job(
    deps: WorkerDeps,
    handlers: Mapping[str, JobHandler],
    *,
    job_id: uuid.UUID,
    organisation_id: uuid.UUID,
    last_attempt: bool,
) -> None:
    """Run one attempt of a job. Raises `JobFailed` so the queue retries the attempt."""
    context = TenantContext(organisation_id=organisation_id)
    async with deps.db.transaction(context) as session:
        claimed = await jobs.claim(session, job_id)
    if claimed is None:
        _log.info("job_skipped", job_id=str(job_id))
        return

    handler = handlers.get(claimed.job_type)
    if handler is None:
        _log.error("job_type_unknown", job_id=str(job_id), job_type=claimed.job_type)
        async with deps.db.transaction(context) as session:
            await jobs.record_failure(session, job_id, UNKNOWN_JOB_TYPE, final=True)
        return

    try:
        result = await handler(deps, claimed)
    except Exception as exc:
        summary = str(exc) if isinstance(exc, JobFailed) else jobs.UNEXPECTED_ERROR
        _log.warning(
            "job_attempt_failed",
            job_id=str(job_id),
            job_type=claimed.job_type,
            attempt=claimed.attempt,
            exc_type=type(exc).__name__,
        )
        async with deps.db.transaction(context) as session:
            await jobs.record_failure(session, job_id, summary, final=last_attempt)
        # `from None` keeps the original exception, which may hold data, out of the
        # traceback the queue stores in Redis.
        raise JobFailed(summary) from None

    async with deps.db.transaction(context) as session:
        await jobs.record_success(session, job_id, result)
    _log.info("job_succeeded", job_id=str(job_id), job_type=claimed.job_type)


def build_settings(
    settings: Settings,
    handlers: Mapping[str, JobHandler],
    renderers: Mapping[EmailTemplate, Renderer],
) -> SettingsDict[Context]:
    """SAQ settings for a worker that runs `handlers` and sends email with `renderers`."""
    deps = WorkerDeps(db=create_database(settings), settings=settings)

    async def run(ctx: Context, *, job_id: str, organisation_id: str) -> None:
        job = ctx["job"]
        with structlog.contextvars.bound_contextvars(org_id=organisation_id):
            await run_job(
                deps,
                handlers,
                job_id=uuid.UUID(job_id),
                organisation_id=uuid.UUID(organisation_id),
                last_attempt=not job.retryable,
            )

    async def send_email_outbox(ctx: Context) -> None:
        await email.send_due(deps.db, deps.settings, renderers)

    async def sweep(ctx: Context) -> None:
        await jobs.redispatch_stale(deps.db, ctx["worker"].queue)

    async def shutdown(ctx: Context) -> None:
        await deps.db.dispose()

    return {
        "queue": jobs.create_queue(settings),
        "functions": [(jobs.RUN_JOB, run), (email.SENDER_JOB, send_email_outbox)],
        "cron_jobs": [
            CronJob(sweep, cron=jobs.SWEEP_CRON),
            CronJob(send_email_outbox, cron=email.SENDER_CRON),
        ],
        "shutdown": shutdown,
        "dequeue_timeout": jobs.DEQUEUE_WAIT_S,
    }


def settings() -> SettingsDict[Context]:
    """Entry point for the `saq` command."""
    app_settings = get_settings()
    configure_logging(app_settings)
    return build_settings(app_settings, HANDLERS, EMAIL_RENDERERS)
