"""Background jobs (ARCHITECTURE §10.9; API §2.4, §2.5, §13).

A service that starts background work:

1. calls `enqueue` inside its own transaction, so the `background_jobs` row is
   committed together with the change that needs it. A repeated idempotency key
   returns the existing job instead of a new one (API §2.4);
2. calls `dispatch` after the commit, which puts the job's IDs on the SAQ queue.
   If Redis is unavailable the row stays `queued`; the worker's sweep
   (`redispatch_stale`, every minute) dispatches such rows again (API §13).

The worker (`app/worker.py`) claims the row, runs the handler registered for the
job type and records the outcome here. Queue payloads hold IDs only, never
personal data (ARCHITECTURE §10.9). SAQ sits behind this module (decision A-01).
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated

import structlog
from fastapi import APIRouter, Path, Request
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError
from saq.queue import Queue
from saq.queue.redis import RedisQueue
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentUser, Principal
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import NotFound
from app.core.permissions import JOBS_JOB_READ, Scope, has_permission
from app.core.routing import API_PREFIX, declare
from app.core.tenancy import TenantContext

QUEUE_NAME = "hrflow"
# The one SAQ function: every job type runs through it (see app/worker.py).
RUN_JOB = "run_job"

# ARCHITECTURE §10.9: retries use exponential backoff, at most 3 attempts in all.
MAX_ATTEMPTS = 3
RETRY_DELAY_S = 5.0
RETRY_BACKOFF_MAX_S = 300.0
TIMEOUT_S = 300
# How long SAQ keeps a finished job's record in Redis. `background_jobs` is the
# record users see.
QUEUE_RECORD_TTL_S = 600

# The worker blocks on Redis for up to DEQUEUE_WAIT_S at a time, so the queue's
# client needs a longer read timeout than the general client's 2 s.
DEQUEUE_WAIT_S = 5.0
QUEUE_SOCKET_TIMEOUT_S = 10.0

# Shown to users instead of an exception's text, which may hold data (API §2.5).
UNEXPECTED_ERROR = "The job failed unexpectedly."

# API §13: the sweep re-dispatches rows still `queued` after STALE_AFTER. A row that
# is in fact waiting on the queue is not run twice: SAQ ignores a dispatch whose job
# ID is already queued, scheduled or running.
STALE_AFTER = timedelta(minutes=2)
SWEEP_BATCH = 500
SWEEP_CRON = "* * * * *"

_log = structlog.get_logger("jobs")


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class JobFailed(Exception):
    """Raised by a job handler with a summary that is safe to show users (API §2.5)."""


@dataclass(frozen=True, slots=True)
class QueuedJob:
    id: uuid.UUID
    organisation_id: uuid.UUID
    status: JobStatus


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    """A job the worker is running: what a handler needs to find its work."""

    id: uuid.UUID
    organisation_id: uuid.UUID
    job_type: str
    subject_type: str | None
    subject_id: uuid.UUID | None
    attempt: int


def create_queue(settings: Settings) -> RedisQueue:
    client = Redis.from_url(
        str(settings.redis_url), socket_timeout=QUEUE_SOCKET_TIMEOUT_S, socket_connect_timeout=2
    )
    return RedisQueue(client, name=QUEUE_NAME)


async def close_queue(queue: Queue) -> None:
    """Close the queue's connections. SAQ contacts Redis to unsubscribe, so an
    unavailable Redis is logged here rather than failing shutdown."""
    try:
        await queue.disconnect()
    except (RedisError, OSError) as exc:
        _log.warning("queue_close_failed", exc_type=type(exc).__name__)


_INSERT = text("""
    INSERT INTO background_jobs
        (organisation_id, job_type, idempotency_key, subject_type, subject_id, enqueued_by)
    VALUES (:organisation_id, :job_type, :key, :subject_type, :subject_id, :enqueued_by)
    ON CONFLICT (idempotency_key) DO NOTHING
    RETURNING id, status
""")
_EXISTING = text("SELECT id, status FROM background_jobs WHERE idempotency_key = :key")


async def enqueue(
    session: AsyncSession,
    context: TenantContext,
    *,
    job_type: str,
    key: str,
    subject_type: str | None = None,
    subject_id: uuid.UUID | None = None,
) -> QueuedJob:
    """Record a job in the caller's transaction; return it, or the existing job for `key`.

    `key` is the job's idempotency key from ARCHITECTURE §10.9 (for example a
    run ID). It is stored with the organisation and job type in front, so keys
    never collide across tenants or job types.
    """
    stored_key = f"{context.organisation_id}:{job_type}:{key}"
    params = {
        "organisation_id": context.organisation_id,
        "job_type": job_type,
        "key": stored_key,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "enqueued_by": context.user_id,
    }
    row = (await session.execute(_INSERT, params)).one_or_none()
    if row is None:
        row = (await session.execute(_EXISTING, {"key": stored_key})).one()
    return QueuedJob(
        id=row.id, organisation_id=context.organisation_id, status=JobStatus(row.status)
    )


async def dispatch(queue: Queue, job: QueuedJob) -> None:
    """Put a committed job on the queue. Call after the transaction has committed.

    SAQ keys the queue entry by job ID, so dispatching a job twice runs it once.
    A Redis failure is logged, not raised: the change is already committed and
    the row stays `queued` for the sweep (API §13).
    """
    if job.status is not JobStatus.QUEUED:
        return
    try:
        await queue.enqueue(
            RUN_JOB,
            key=str(job.id),
            job_id=str(job.id),
            organisation_id=str(job.organisation_id),
            timeout=TIMEOUT_S,
            retries=MAX_ATTEMPTS,
            retry_delay=RETRY_DELAY_S,
            retry_backoff=RETRY_BACKOFF_MAX_S,
            ttl=QUEUE_RECORD_TTL_S,
        )
    except (RedisError, OSError) as exc:
        _log.warning("job_dispatch_failed", job_id=str(job.id), exc_type=type(exc).__name__)


# DB-11: the only cross-tenant read of jobs; it returns IDs only (DATABASE §8.5).
_STALE = text("SELECT id, organisation_id FROM jobs_stale_queued(:older_than, :limit)")


async def redispatch_stale(db: Database, queue: Queue) -> int:
    """Dispatch again every tenant job left `queued` for longer than STALE_AFTER.

    Runs for no tenant: the definer function `jobs_stale_queued` lists the rows
    across organisations. Returns how many were dispatched.
    """
    async with db.pre_tenant_transaction() as session:
        params = {"older_than": STALE_AFTER, "limit": SWEEP_BATCH}
        rows = (await session.execute(_STALE, params)).all()
    for row in rows:
        await dispatch(queue, QueuedJob(row.id, row.organisation_id, JobStatus.QUEUED))
    if rows:
        _log.info("jobs_redispatched", count=len(rows))
    return len(rows)


# A job already finished is not claimed again, so a duplicate delivery is a no-op.
_CLAIM = text("""
    UPDATE background_jobs
    SET status = 'running', attempts = attempts + 1, started_at = coalesce(started_at, now())
    WHERE id = :id AND status IN ('queued', 'running')
    RETURNING id, organisation_id, job_type, subject_type, subject_id, attempts
""")
_SUCCEED = text("""
    UPDATE background_jobs
    SET status = 'succeeded', result = CAST(:result AS jsonb), error = NULL, finished_at = now()
    WHERE id = :id
""")
_FAIL = text("""
    UPDATE background_jobs
    SET status = :status, error = :error,
        finished_at = CASE WHEN :status = 'failed' THEN now() END
    WHERE id = :id
""")


async def claim(session: AsyncSession, job_id: uuid.UUID) -> ClaimedJob | None:
    row = (await session.execute(_CLAIM, {"id": job_id})).one_or_none()
    if row is None:
        return None
    return ClaimedJob(
        id=row.id,
        organisation_id=row.organisation_id,
        job_type=row.job_type,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        attempt=row.attempts,
    )


async def record_success(
    session: AsyncSession, job_id: uuid.UUID, result: Mapping[str, str] | None
) -> None:
    """`result` holds references only (IDs, counts), never personal data (DATABASE §5.15)."""
    payload = None if result is None else json.dumps(dict(result))
    await session.execute(_SUCCEED, {"id": job_id, "result": payload})


async def record_failure(
    session: AsyncSession, job_id: uuid.UUID, error: str, *, final: bool
) -> None:
    """A failed attempt that will be retried goes back to `queued`; the last one is `failed`."""
    status = JobStatus.FAILED if final else JobStatus.QUEUED
    await session.execute(_FAIL, {"id": job_id, "status": status.value, "error": error})


# --- Job status endpoint (API §2.5) ---------------------------------------------------

router = APIRouter(prefix=f"{API_PREFIX}/jobs", tags=["jobs"])


class JobStatusResponse(BaseModel):
    id: uuid.UUID
    job_type: str
    status: JobStatus
    subject_type: str | None
    subject_id: uuid.UUID | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


_STATUS = text("""
    SELECT id, job_type, status, subject_type, subject_id, error, created_at, finished_at,
           enqueued_by
    FROM background_jobs
    WHERE id = :id
""")


async def get_job_status(db: Database, user: Principal, job_id: uuid.UUID) -> JobStatusResponse:
    """A job's status for `user`.

    Another organisation's job (hidden by RLS), and another user's job for a
    caller without org scope, both raise `NotFound` (API §2.5, §3.3).
    """
    async with db.transaction(user.tenant_context) as session:
        row = (await session.execute(_STATUS, {"id": job_id})).one_or_none()
    if row is None:
        raise NotFound
    allowed = has_permission(user.roles, JOBS_JOB_READ, Scope.ORG) or (
        row.enqueued_by == user.user_id and has_permission(user.roles, JOBS_JOB_READ, Scope.OWN)
    )
    if not allowed:
        raise NotFound
    return JobStatusResponse(
        id=row.id,
        job_type=row.job_type,
        status=row.status,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        error=row.error,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


@router.get("/{job_id}", openapi_extra=declare(JOBS_JOB_READ))
async def get_job(
    job_id: Annotated[uuid.UUID, Path()], user: CurrentUser, request: Request
) -> JobStatusResponse:
    return await get_job_status(request.app.state.db, user, job_id)
