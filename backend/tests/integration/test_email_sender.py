"""The outbox sender against real Postgres, Redis and Mailpit (API §9.4; DB-13)."""

import os
import uuid
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr

import httpx
import pytest
from pydantic import BaseModel
from saq import Worker
from sqlalchemy import Engine, text

from app.core import email, jobs
from app.core.config import Settings
from app.core.db import Database
from app.core.email import EmailTemplate, RenderedEmail, queue_email
from app.core.tenancy import TenantContext
from app.worker import build_settings
from tests.integration.test_current_user import People
from tests.integration.test_jobs import isolated_queue, people

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("clean_database")]

# Fixtures shared with test_jobs (imported so pytest registers them here).
__all__ = ["isolated_queue", "people"]

MAILPIT_API = os.environ.get("MAILPIT_API_URL", "http://localhost:8025")


class WelcomeProbe(BaseModel):
    first_name: str


def render_welcome(params: dict[str, object]) -> RenderedEmail:
    probe = WelcomeProbe.model_validate(params)
    return RenderedEmail(subject="Welcome to HRFlow", text=f"Hello {probe.first_name}.")


RENDERERS = {EmailTemplate.WELCOME: render_welcome}


def recipient() -> str:
    # Mailpit keeps messages between runs: every test uses its own address.
    return f"probe-{uuid.uuid4().hex[:12]}@example.test"


async def queue(
    database: Database,
    org_id: uuid.UUID,
    to_email: str,
    template: EmailTemplate = EmailTemplate.WELCOME,
) -> uuid.UUID:
    context = TenantContext(organisation_id=org_id)
    async with database.transaction(context) as session:
        return await queue_email(
            session,
            context,
            to_email=to_email,
            template=template,
            params=WelcomeProbe(first_name="Asha"),
        )


def row(app_engine: Engine, org_id: uuid.UUID, outbox_id: uuid.UUID) -> dict[str, object]:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        found = connection.execute(
            text("SELECT * FROM email_outbox WHERE id = :i"), {"i": outbox_id}
        ).mappings()
        return dict(found.one())


def update(app_engine: Engine, org_id: uuid.UUID, outbox_id: uuid.UUID, sql_set: str) -> None:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        connection.execute(
            text(f"UPDATE email_outbox SET {sql_set} WHERE id = :i"),  # noqa: S608 - test literals
            {"i": outbox_id},
        )


async def mailbox(to_email: str) -> list[dict[str, object]]:
    async with httpx.AsyncClient(base_url=MAILPIT_API) as client:
        response = await client.get("/api/v1/search", params={"query": f"to:{to_email}"})
    response.raise_for_status()
    messages: list[dict[str, object]] = response.json()["messages"]
    return messages


async def message_detail(message_id: object) -> dict[str, object]:
    async with httpx.AsyncClient(base_url=MAILPIT_API) as client:
        response = await client.get(f"/api/v1/message/{message_id}")
    response.raise_for_status()
    detail: dict[str, object] = response.json()
    return detail


def without_smtp(settings: Settings) -> Settings:
    return settings.model_copy(update={"smtp_port": 1})


@pytest.fixture
def org_id(people: People) -> uuid.UUID:
    return people.organisation()


async def test_a_due_email_is_sent_once_with_a_stable_message_id(
    settings: Settings, database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)

    assert await email.send_due(database, settings, RENDERERS) == 1
    assert await email.send_due(database, settings, RENDERERS) == 0

    sender_name, sender_address = parseaddr(settings.email_from)
    [message] = await mailbox(to_email)
    assert message["Subject"] == "Welcome to HRFlow"
    assert message["MessageID"] == f"{outbox_id}@{sender_address.rpartition('@')[2]}"
    detail = await message_detail(message["ID"])
    body = detail["Text"]
    assert isinstance(body, str)
    assert body.strip() == "Hello Asha."
    assert detail["From"] == {"Name": sender_name, "Address": sender_address}
    stored = row(app_engine, org_id, outbox_id)
    assert (stored["status"], stored["attempts"], stored["last_error"]) == ("sent", 1, None)
    assert stored["sent_at"] is not None
    assert stored["template_params"] == {}  # API-12: cleared once sent


async def test_due_emails_of_every_organisation_are_sent(
    settings: Settings, database: Database, people: People
) -> None:
    addresses = [recipient(), recipient()]
    for to_email in addresses:
        await queue(database, people.organisation(), to_email)

    assert await email.send_due(database, settings, RENDERERS) == 2
    for to_email in addresses:
        assert len(await mailbox(to_email)) == 1


async def test_an_email_not_yet_due_waits(
    settings: Settings, database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)
    update(app_engine, org_id, outbox_id, "next_attempt_at = now() + interval '1 minute'")

    assert await email.send_due(database, settings, RENDERERS) == 0
    assert await mailbox(to_email) == []


@pytest.mark.parametrize(("attempt", "minutes"), [(1, 1), (2, 5), (3, 15), (4, 60)])
async def test_a_failed_attempt_is_retried_after_the_schedule(
    settings: Settings,
    database: Database,
    app_engine: Engine,
    org_id: uuid.UUID,
    attempt: int,
    minutes: int,
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)
    update(app_engine, org_id, outbox_id, f"attempts = {attempt - 1}")

    before = datetime.now(UTC)
    assert await email.send_due(database, without_smtp(settings), RENDERERS) == 0

    stored = row(app_engine, org_id, outbox_id)
    assert (stored["status"], stored["attempts"]) == ("pending", attempt)
    assert stored["last_error"] == "Could not deliver (ConnectionRefusedError)."
    assert stored["template_params"] == {"first_name": "Asha"}  # kept for the retry
    next_attempt_at = stored["next_attempt_at"]
    assert isinstance(next_attempt_at, datetime)
    expected = before + timedelta(minutes=minutes)
    assert expected - timedelta(seconds=5) <= next_attempt_at <= expected + timedelta(seconds=5)


async def test_the_fifth_failed_attempt_is_final(
    settings: Settings, database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    outbox_id = await queue(database, org_id, recipient())
    update(app_engine, org_id, outbox_id, "attempts = 4")

    await email.send_due(database, without_smtp(settings), RENDERERS)

    stored = row(app_engine, org_id, outbox_id)
    assert (stored["status"], stored["attempts"]) == ("failed", 5)
    assert stored["template_params"] == {}  # API-12: cleared once failed
    assert await email.send_due(database, settings, RENDERERS) == 0


@pytest.mark.parametrize(
    ("renderers", "error"),
    [
        ({}, email.TEMPLATE_UNAVAILABLE),
        (
            {EmailTemplate.WELCOME: lambda p: render_welcome({"wrong": p})},
            email.INVALID_PARAMS,
        ),
    ],
)
async def test_a_template_problem_fails_without_retrying(
    settings: Settings,
    database: Database,
    app_engine: Engine,
    org_id: uuid.UUID,
    renderers: dict[EmailTemplate, email.Renderer],
    error: str,
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)

    assert await email.send_due(database, settings, renderers) == 0

    stored = row(app_engine, org_id, outbox_id)
    assert (stored["status"], stored["attempts"], stored["last_error"]) == ("failed", 1, error)
    assert await mailbox(to_email) == []


async def test_an_interrupted_send_is_resent_after_its_lease(
    settings: Settings, database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    leased, expired = recipient(), recipient()
    leased_id = await queue(database, org_id, leased)
    expired_id = await queue(database, org_id, expired)
    update(
        app_engine,
        org_id,
        leased_id,
        "status = 'sending', attempts = 1, next_attempt_at = now() + interval '4 minutes'",
    )
    update(
        app_engine,
        org_id,
        expired_id,
        "status = 'sending', attempts = 1, next_attempt_at = now() - interval '1 second'",
    )

    assert await email.send_due(database, settings, RENDERERS) == 1

    assert await mailbox(leased) == []
    assert len(await mailbox(expired)) == 1
    assert row(app_engine, org_id, expired_id)["attempts"] == 2


async def test_a_row_leased_by_another_sender_is_not_claimed(
    settings: Settings,
    database: Database,
    app_engine: Engine,
    org_id: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)
    # Another worker claimed the row and is sending it (its lease runs 4 more minutes)...
    update(
        app_engine,
        org_id,
        outbox_id,
        "status = 'sending', attempts = 1, next_attempt_at = now() + interval '4 minutes'",
    )
    # ...after this sender's lookup had already listed it as due.
    listed = text(
        "SELECT CAST(:id AS uuid) AS id, CAST(:org AS uuid) AS organisation_id WHERE :limit > 0"
    ).bindparams(id=str(outbox_id), org=str(org_id))
    monkeypatch.setattr(email, "_DUE", listed)

    assert await email.send_due(database, settings, RENDERERS) == 0
    assert await mailbox(to_email) == []
    assert row(app_engine, org_id, outbox_id)["attempts"] == 1


async def test_an_interrupted_last_attempt_is_not_sent_again(
    settings: Settings, database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    to_email = recipient()
    outbox_id = await queue(database, org_id, to_email)
    update(
        app_engine,
        org_id,
        outbox_id,
        "status = 'sending', attempts = 5, next_attempt_at = now() - interval '1 second'",
    )

    assert await email.send_due(database, settings, RENDERERS) == 0
    assert await mailbox(to_email) == []


async def test_the_lookup_returns_ids_only(database: Database, org_id: uuid.UUID) -> None:
    outbox_id = await queue(database, org_id, recipient())

    async with database.pre_tenant_transaction() as session:
        found = (await session.execute(text("SELECT * FROM email_due_outbox(10)"))).mappings()
        rows = [dict(r) for r in found.all()]
        hidden = (await session.execute(text("SELECT count(*) FROM email_outbox"))).scalar_one()

    assert rows == [{"id": outbox_id, "organisation_id": org_id}]
    assert hidden == 0  # RLS still hides the rows themselves


@pytest.mark.parametrize(
    ("sql_set", "listed"),
    [
        ("status = 'pending'", True),
        ("status = 'sending', attempts = 1, next_attempt_at = now() - interval '1 second'", True),
        ("status = 'sending', attempts = 1, next_attempt_at = now() + interval '1 minute'", False),
        ("next_attempt_at = now() + interval '1 minute'", False),
        ("status = 'sent', sent_at = now()", False),
        ("status = 'failed', attempts = 5", False),
        ("status = 'sending', attempts = 5, next_attempt_at = now() - interval '1 second'", False),
    ],
)
async def test_the_lookup_lists_only_due_rows_with_attempts_left(
    database: Database, app_engine: Engine, org_id: uuid.UUID, sql_set: str, listed: bool
) -> None:
    outbox_id = await queue(database, org_id, recipient())
    update(app_engine, org_id, outbox_id, sql_set)

    async with database.pre_tenant_transaction() as session:
        ids = (await session.execute(text("SELECT id FROM email_due_outbox(10)"))).scalars().all()

    assert (outbox_id in ids) is listed


async def test_nudge_puts_one_sender_run_on_the_queue(settings: Settings) -> None:
    queue_ = jobs.create_queue(settings)
    try:
        await email.nudge_sender(queue_)
        await email.nudge_sender(queue_)
        assert await queue_.count("queued") == 1
        assert await queue_.job(email.SENDER_JOB) is not None
    finally:
        await jobs.close_queue(queue_)


async def test_nudge_without_redis_does_not_raise(settings: Settings) -> None:
    unreachable = settings.model_copy(
        update={"redis_url": settings.redis_url.__class__("redis://127.0.0.1:1/0")}
    )
    queue_ = jobs.create_queue(unreachable)
    try:
        await email.nudge_sender(queue_)
    finally:
        await jobs.close_queue(queue_)


async def test_the_worker_sends_on_a_nudge_and_every_30_seconds(
    settings: Settings,
    database: Database,
    org_id: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(email, "RENDERERS", RENDERERS)
    to_email = recipient()
    await queue(database, org_id, to_email)
    config = build_settings(settings, {})
    [cron] = [c for c in config["cron_jobs"] if c.function.__name__ == "send_email_outbox"]
    assert cron.cron == "* * * * * */30"

    await email.nudge_sender(config["queue"])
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

    assert len(await mailbox(to_email)) == 1
