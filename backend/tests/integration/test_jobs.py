"""Background jobs against real Postgres and Redis (ARCHITECTURE §10.9; API §2.4, §2.5, §13)."""

import uuid
from collections.abc import Iterator, Mapping

import pytest
from fastapi.testclient import TestClient
from saq import Worker
from sqlalchemy import Engine, text

from app.core import jobs
from app.core.config import Settings
from app.core.db import Database
from app.core.jobs import ClaimedJob, JobFailed, QueuedJob
from app.core.tenancy import TenantContext
from app.main import create_app
from app.worker import UNKNOWN_JOB_TYPE, JobHandler, WorkerDeps, build_settings
from tests.integration.test_current_user import Member, People, bearer

pytestmark = pytest.mark.usefixtures("clean_database")

# Synthetic data that must never reach the job's error or the queue's record.
SECRET_DETAIL = "salary=98765 for probe-person@example.test"


@pytest.fixture(autouse=True)
def isolated_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    # Redis is shared between test runs: each test gets its own queue, and retries
    # run at once so the burst worker sees them.
    monkeypatch.setattr(jobs, "QUEUE_NAME", f"test-{uuid.uuid4().hex[:12]}")
    monkeypatch.setattr(jobs, "RETRY_DELAY_S", 0.0)


@pytest.fixture
def people(platform_engine: Engine, app_engine: Engine) -> People:
    return People(platform_engine, app_engine)


async def record_job(
    database: Database, member: Member, *, job_type: str = "probe", key: str = "k1"
) -> QueuedJob:
    context = TenantContext(organisation_id=member.org_id, user_id=member.user_id)
    async with database.transaction(context) as session:
        return await jobs.enqueue(
            session,
            context,
            job_type=job_type,
            key=key,
            subject_type="probe_subject",
            subject_id=member.user_id,
        )


async def enqueue_and_run(
    settings: Settings, database: Database, member: Member, handlers: Mapping[str, JobHandler]
) -> QueuedJob:
    job = await record_job(database, member)
    queue = jobs.create_queue(settings)
    try:
        await jobs.dispatch(queue, job)
    finally:
        await jobs.close_queue(queue)
    await run_worker(settings, handlers)
    return job


async def run_worker(settings: Settings, handlers: Mapping[str, JobHandler]) -> None:
    """Process everything queued, then stop."""
    config = build_settings(settings, handlers, {})
    worker = Worker(
        config["queue"],
        config["functions"],
        shutdown=config["shutdown"],
        burst=True,
        dequeue_timeout=0.5,
    )
    try:
        await worker.start()
    finally:
        await jobs.close_queue(config["queue"])


def job_row(app_engine: Engine, job: QueuedJob) -> dict[str, object]:
    with app_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": str(job.organisation_id)}
        )
        row = connection.execute(
            text("SELECT * FROM background_jobs WHERE id = :id"), {"id": job.id}
        ).one()
    return dict(row._mapping)


class Calls:
    """A handler that fails a set number of times before it succeeds."""

    def __init__(self, failures: int = 0, error: Exception | None = None) -> None:
        self.failures = failures
        self.error = error or JobFailed("The probe could not finish.")
        self.seen: list[ClaimedJob] = []

    async def __call__(self, deps: WorkerDeps, job: ClaimedJob) -> Mapping[str, str] | None:
        self.seen.append(job)
        if len(self.seen) <= self.failures:
            raise self.error
        return {"probe_id": str(job.subject_id)}


# --- enqueue -------------------------------------------------------------------------


@pytest.mark.anyio
async def test_enqueue_records_a_queued_job_for_the_caller(
    database: Database, people: People, app_engine: Engine
) -> None:
    member = people.member("employee")
    job = await record_job(database, member)

    row = job_row(app_engine, job)
    assert job.status is jobs.JobStatus.QUEUED
    assert row["status"] == "queued"
    assert row["organisation_id"] == member.org_id
    assert row["enqueued_by"] == member.user_id
    assert row["job_type"] == "probe"
    assert row["attempts"] == 0


@pytest.mark.anyio
async def test_repeated_key_returns_the_existing_job(
    database: Database, people: People, app_engine: Engine
) -> None:
    member = people.member("employee")
    first = await record_job(database, member)
    second = await record_job(database, member)
    other_type = await record_job(database, member, job_type="other")

    assert second.id == first.id
    assert other_type.id != first.id
    with app_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": str(member.org_id)}
        )
        count = connection.execute(text("SELECT count(*) FROM background_jobs")).scalar_one()
    assert count == 2


@pytest.mark.anyio
async def test_the_same_key_in_two_organisations_makes_two_jobs(
    database: Database, people: People
) -> None:
    first = await record_job(database, people.member("employee"))
    second = await record_job(database, people.member("employee"))

    assert first.id != second.id


@pytest.mark.anyio
async def test_dispatch_without_redis_leaves_the_job_queued(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    job = await record_job(database, people.member("employee"))
    unreachable = settings.model_copy(
        update={"redis_url": settings.redis_url.__class__("redis://127.0.0.1:1/0")}
    )
    queue = jobs.create_queue(unreachable)
    try:
        await jobs.dispatch(queue, job)  # logged, not raised (API §13)
    finally:
        await jobs.close_queue(queue)

    assert job_row(app_engine, job)["status"] == "queued"


# --- worker --------------------------------------------------------------------------


@pytest.mark.anyio
async def test_worker_runs_the_handler_and_records_success(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    member = people.member("employee")
    handler = Calls()
    job = await enqueue_and_run(settings, database, member, {"probe": handler})

    row = job_row(app_engine, job)
    assert row["status"] == "succeeded"
    assert row["attempts"] == 1
    assert row["result"] == {"probe_id": str(member.user_id)}
    assert row["error"] is None
    assert row["started_at"] is not None
    assert row["finished_at"] is not None
    [claimed] = handler.seen
    assert (claimed.id, claimed.organisation_id) == (job.id, member.org_id)
    assert (claimed.subject_type, claimed.subject_id) == ("probe_subject", member.user_id)


@pytest.mark.anyio
async def test_a_failed_attempt_is_retried(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    handler = Calls(failures=1)
    job = await enqueue_and_run(settings, database, people.member("employee"), {"probe": handler})

    row = job_row(app_engine, job)
    assert row["status"] == "succeeded"
    assert row["attempts"] == 2
    assert row["error"] is None
    assert [c.attempt for c in handler.seen] == [1, 2]


@pytest.mark.anyio
async def test_a_job_fails_after_the_last_attempt_with_its_safe_summary(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    handler = Calls(failures=jobs.MAX_ATTEMPTS)
    job = await enqueue_and_run(settings, database, people.member("employee"), {"probe": handler})

    row = job_row(app_engine, job)
    assert row["status"] == "failed"
    assert row["attempts"] == jobs.MAX_ATTEMPTS
    assert row["error"] == "The probe could not finish."
    assert row["finished_at"] is not None
    assert len(handler.seen) == jobs.MAX_ATTEMPTS


@pytest.mark.anyio
async def test_unexpected_errors_keep_their_details_out_of_the_job_and_queue(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    handler = Calls(failures=jobs.MAX_ATTEMPTS, error=ValueError(SECRET_DETAIL))
    job = await enqueue_and_run(settings, database, people.member("employee"), {"probe": handler})

    row = job_row(app_engine, job)
    assert row["status"] == "failed"
    assert row["error"] == jobs.UNEXPECTED_ERROR
    queue = jobs.create_queue(settings)
    try:
        record = await queue.job(str(job.id))
    finally:
        await jobs.close_queue(queue)
    assert record is not None
    assert record.error is not None
    assert "98765" not in record.error
    assert "example.test" not in record.error


@pytest.mark.anyio
async def test_an_unknown_job_type_fails_without_retrying(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    job = await enqueue_and_run(settings, database, people.member("employee"), {})

    row = job_row(app_engine, job)
    assert row["status"] == "failed"
    assert row["attempts"] == 1
    assert row["error"] == UNKNOWN_JOB_TYPE


@pytest.mark.anyio
async def test_a_finished_job_is_not_run_again(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    member = people.member("employee")
    handler = Calls()
    job = await enqueue_and_run(settings, database, member, {"probe": handler})

    # A late duplicate delivery of the same job (for example from the sweep).
    queue = jobs.create_queue(settings)
    try:
        await queue.enqueue(
            jobs.RUN_JOB,
            key=f"{job.id}-again",
            job_id=str(job.id),
            organisation_id=str(member.org_id),
        )
    finally:
        await jobs.close_queue(queue)
    await run_worker(settings, {"probe": handler})

    assert len(handler.seen) == 1
    assert job_row(app_engine, job)["attempts"] == 1


@pytest.mark.anyio
async def test_a_payload_with_the_wrong_organisation_finds_no_job(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    job = await record_job(database, people.member("employee"))
    queue = jobs.create_queue(settings)
    try:
        await queue.enqueue(
            jobs.RUN_JOB,
            key=str(job.id),
            job_id=str(job.id),
            organisation_id=str(people.organisation()),
        )
    finally:
        await jobs.close_queue(queue)
    handler = Calls()
    await run_worker(settings, {"probe": handler})

    assert handler.seen == []
    assert job_row(app_engine, job)["status"] == "queued"


# --- GET /jobs/{id} ------------------------------------------------------------------


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def path(job_id: uuid.UUID | str) -> str:
    return f"/api/v1/jobs/{job_id}"


@pytest.mark.anyio
async def test_the_user_who_enqueued_a_job_sees_its_status(
    api: TestClient, settings: Settings, database: Database, people: People
) -> None:
    member = people.member("employee")
    job = await record_job(database, member)

    response = api.get(path(job.id), headers=bearer(settings, member.user_id, member.org_id))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(job.id)
    assert body["job_type"] == "probe"
    assert body["status"] == "queued"
    assert body["subject_type"] == "probe_subject"
    assert body["subject_id"] == str(member.user_id)
    assert body["error"] is None
    assert body["finished_at"] is None
    assert set(body) == {
        "id",
        "job_type",
        "status",
        "subject_type",
        "subject_id",
        "error",
        "created_at",
        "finished_at",
    }


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["org_admin", "hr_manager"])
async def test_org_admin_and_hr_see_any_job_in_their_organisation(
    api: TestClient, settings: Settings, database: Database, people: People, role: str
) -> None:
    owner = people.member("employee")
    job = await record_job(database, owner)
    reader = people.member(role, org_id=owner.org_id)

    response = api.get(path(job.id), headers=bearer(settings, reader.user_id, reader.org_id))

    assert response.status_code == 200


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["employee", "manager", "recruiter"])
async def test_another_users_job_is_not_found_without_org_scope(
    api: TestClient, settings: Settings, database: Database, people: People, role: str
) -> None:
    owner = people.member("employee")
    job = await record_job(database, owner)
    other = people.member(role, org_id=owner.org_id)

    response = api.get(path(job.id), headers=bearer(settings, other.user_id, other.org_id))

    assert response.status_code == 404


@pytest.mark.anyio
async def test_another_organisations_job_is_not_found(
    api: TestClient, settings: Settings, database: Database, people: People
) -> None:
    job = await record_job(database, people.member("employee"))
    outsider = people.member("org_admin")

    response = api.get(path(job.id), headers=bearer(settings, outsider.user_id, outsider.org_id))

    assert response.status_code == 404


def test_job_status_needs_a_token(api: TestClient) -> None:
    assert api.get(path(uuid.uuid4())).status_code == 401


def test_job_status_rejects_a_malformed_id(
    api: TestClient, settings: Settings, people: People
) -> None:
    member = people.member("employee")
    headers = bearer(settings, member.user_id, member.org_id)

    assert api.get(path("not-a-uuid"), headers=headers).status_code == 422
