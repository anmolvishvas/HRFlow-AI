"""The worker's sweep for stranded queued jobs (API §13; DATABASE §8.5, DB-11)."""

import pytest
from saq import Worker
from saq.types import Context
from sqlalchemy import Engine, text

from app.core import jobs
from app.core.config import Settings
from app.core.db import Database
from app.core.jobs import QueuedJob
from app.worker import build_settings
from tests.integration.test_current_user import People
from tests.integration.test_jobs import (
    Calls,
    isolated_queue,
    job_row,
    people,
    record_job,
    run_worker,
)

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("clean_database")]

# Fixtures shared with test_jobs (imported so pytest registers them here).
__all__ = ["isolated_queue", "people"]


def age(app_engine: Engine, job: QueuedJob, *, status: str = "queued") -> None:
    """Make a job look older than STALE_AFTER, optionally in another status."""
    with app_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": str(job.organisation_id)}
        )
        connection.execute(
            text("""
                UPDATE background_jobs
                SET created_at = now() - interval '10 minutes', status = :status
                WHERE id = :id
            """),
            {"id": job.id, "status": status},
        )


async def sweep(settings: Settings, database: Database) -> int:
    queue = jobs.create_queue(settings)
    try:
        return await jobs.redispatch_stale(database, queue)
    finally:
        await jobs.close_queue(queue)


async def queued_record_exists(settings: Settings, job: QueuedJob) -> bool:
    queue = jobs.create_queue(settings)
    try:
        return await queue.job(str(job.id)) is not None
    finally:
        await jobs.close_queue(queue)


async def test_sweep_dispatches_stranded_jobs_of_every_organisation(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    stranded = [
        await record_job(database, people.member("employee")),
        await record_job(database, people.member("employee")),
    ]
    for job in stranded:
        age(app_engine, job)

    assert await sweep(settings, database) == 2
    handler = Calls()
    await run_worker(settings, {"probe": handler})

    assert {c.id for c in handler.seen} == {job.id for job in stranded}
    assert {c.organisation_id for c in handler.seen} == {j.organisation_id for j in stranded}
    assert all(job_row(app_engine, job)["status"] == "succeeded" for job in stranded)


async def test_sweep_leaves_recent_jobs_alone(
    settings: Settings, database: Database, people: People
) -> None:
    job = await record_job(database, people.member("employee"))

    assert await sweep(settings, database) == 0
    assert not await queued_record_exists(settings, job)


@pytest.mark.parametrize("status", ["running", "succeeded", "failed"])
async def test_sweep_ignores_jobs_that_are_not_queued(
    settings: Settings, database: Database, people: People, app_engine: Engine, status: str
) -> None:
    job = await record_job(database, people.member("employee"))
    age(app_engine, job, status=status)

    assert await sweep(settings, database) == 0
    assert not await queued_record_exists(settings, job)


async def test_a_job_already_on_the_queue_runs_once(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    job = await record_job(database, people.member("employee"))
    queue = jobs.create_queue(settings)
    try:
        await jobs.dispatch(queue, job)
    finally:
        await jobs.close_queue(queue)
    age(app_engine, job)  # e.g. the worker was down for a while

    assert await sweep(settings, database) == 1
    handler = Calls()
    await run_worker(settings, {"probe": handler})

    assert len(handler.seen) == 1


async def test_sweep_is_capped_per_run(
    settings: Settings,
    database: Database,
    people: People,
    app_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    member = people.member("employee")
    for key in ("a", "b", "c"):
        age(app_engine, await record_job(database, member, key=key))
    monkeypatch.setattr(jobs, "SWEEP_BATCH", 2)

    assert await sweep(settings, database) == 2


async def test_the_lookup_returns_ids_only(
    database: Database, people: People, app_engine: Engine
) -> None:
    job = await record_job(database, people.member("employee"))
    age(app_engine, job)

    async with database.pre_tenant_transaction() as session:
        result = await session.execute(
            text("SELECT * FROM jobs_stale_queued(interval '1 minute', 10)")
        )
        rows = result.mappings().all()

    assert [dict(row) for row in rows] == [{"id": job.id, "organisation_id": job.organisation_id}]


async def test_without_a_tenant_context_the_app_still_sees_no_job_rows(
    database: Database, people: People, app_engine: Engine
) -> None:
    # The definer function is the only cross-tenant path; RLS stays closed otherwise.
    age(app_engine, await record_job(database, people.member("employee")))

    async with database.pre_tenant_transaction() as session:
        count = (await session.execute(text("SELECT count(*) FROM background_jobs"))).scalar_one()

    assert count == 0


async def test_the_worker_runs_the_sweep_every_minute(
    settings: Settings, database: Database, people: People, app_engine: Engine
) -> None:
    job = await record_job(database, people.member("employee"))
    age(app_engine, job)
    config = build_settings(settings, {}, {})
    worker = Worker(config["queue"], config["functions"], cron_jobs=config["cron_jobs"])
    [cron] = [c for c in config["cron_jobs"] if c.function.__name__ == "sweep"]

    try:
        assert cron.cron == "* * * * *"
        await cron.function(Context(worker=worker))
        assert await queued_record_exists(settings, job)
    finally:
        await config["shutdown"](Context(worker=worker))
        await jobs.close_queue(config["queue"])
