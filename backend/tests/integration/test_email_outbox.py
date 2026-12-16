"""Email outbox writer and table rules (FR-NOT-02; DATABASE §5.15; API §9.4)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from app.core.db import Database
from app.core.email import EmailTemplate, queue_email
from app.core.tenancy import TenantContext
from tests.integration.test_current_user import People

pytestmark = pytest.mark.usefixtures("clean_database")


class ProbeParams(BaseModel):
    """Stands in for a template's parameter model (synthetic values only)."""

    first_name: str
    link: str


@pytest.fixture
def people(platform_engine: Engine, app_engine: Engine) -> People:
    return People(platform_engine, app_engine)


@pytest.fixture
def org_id(people: People) -> uuid.UUID:
    return people.organisation()


@pytest.fixture
def tenant(app_engine: Engine, org_id: uuid.UUID) -> Iterator[Connection]:
    """A connection in one transaction with `org_id` as the tenant context."""
    with app_engine.connect() as connection, connection.begin():
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        yield connection


def outbox_rows(app_engine: Engine, org_id: uuid.UUID) -> list[dict[str, object]]:
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        rows = connection.execute(text("SELECT * FROM email_outbox")).mappings().all()
    return [dict(row) for row in rows]


async def write(database: Database, org_id: uuid.UUID) -> uuid.UUID:
    context = TenantContext(organisation_id=org_id)
    async with database.transaction(context) as session:
        return await queue_email(
            session,
            context,
            to_email="Asha.Probe@Example.test",
            template=EmailTemplate.WELCOME,
            params=ProbeParams(first_name="Asha", link="https://app.example.test/x"),
        )


@pytest.mark.anyio
async def test_queue_email_adds_a_pending_row_due_now(
    database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    before = datetime.now(UTC)
    outbox_id = await write(database, org_id)

    [row] = outbox_rows(app_engine, org_id)
    assert row["id"] == outbox_id
    assert row["organisation_id"] == org_id
    assert row["to_email"] == "Asha.Probe@Example.test"
    assert row["template"] == "welcome"
    assert row["template_params"] == {"first_name": "Asha", "link": "https://app.example.test/x"}
    assert (row["status"], row["attempts"], row["sent_at"], row["last_error"]) == (
        "pending",
        0,
        None,
        None,
    )
    next_attempt_at = row["next_attempt_at"]
    assert isinstance(next_attempt_at, datetime)
    assert before - timedelta(seconds=5) <= next_attempt_at <= datetime.now(UTC)


class _Rollback(Exception):
    pass


async def write_then_fail(database: Database, org_id: uuid.UUID) -> None:
    context = TenantContext(organisation_id=org_id)
    async with database.transaction(context) as session:
        await queue_email(
            session,
            context,
            to_email="probe@example.test",
            template=EmailTemplate.WELCOME,
            params=ProbeParams(first_name="Asha", link="https://app.example.test/x"),
        )
        raise _Rollback


@pytest.mark.anyio
async def test_no_email_exists_when_the_change_rolls_back(
    database: Database, app_engine: Engine, org_id: uuid.UUID
) -> None:
    with pytest.raises(_Rollback):
        await write_then_fail(database, org_id)

    assert outbox_rows(app_engine, org_id) == []


def test_template_names_match_the_database(tenant: Connection, org_id: uuid.UUID) -> None:
    for template in EmailTemplate:
        tenant.execute(
            text("""
                INSERT INTO email_outbox (organisation_id, to_email, template, template_params)
                VALUES (:o, 'probe@example.test', :t, '{}')
            """),
            {"o": org_id, "t": template.value},
        )


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("template", "'newsletter'"),
        ("template_params", "'[]'::jsonb"),
        ("status", "'bounced'"),
        ("attempts", "6"),
        ("attempts", "-1"),
    ],
)
def test_invalid_values_are_rejected(
    tenant: Connection, org_id: uuid.UUID, column: str, value: str
) -> None:
    values = {
        "template": "'welcome'",
        "template_params": "'{}'::jsonb",
        "status": "'pending'",
        "attempts": "0",
    }
    values[column] = value
    with pytest.raises(IntegrityError):
        tenant.execute(
            text(f"""
                INSERT INTO email_outbox (organisation_id, to_email, {", ".join(values)})
                VALUES (:o, 'probe@example.test', {", ".join(values.values())})
            """),  # noqa: S608 - fixed column names and literals from this test only
            {"o": org_id},
        )


@pytest.mark.parametrize(
    ("status", "sent_at"),
    [("sent", None), ("pending", "now()"), ("failed", "now()")],
)
def test_sent_at_is_set_exactly_when_sent(
    tenant: Connection, org_id: uuid.UUID, status: str, sent_at: str | None
) -> None:
    with pytest.raises(IntegrityError):
        tenant.execute(
            text(f"""
                INSERT INTO email_outbox (organisation_id, to_email, template, template_params,
                                          status, sent_at)
                VALUES (:o, 'probe@example.test', 'welcome', '{{}}', :s, {sent_at or "NULL"})
            """),  # noqa: S608 - fixed literals from this test only
            {"o": org_id, "s": status},
        )


def test_updated_at_moves_on_update(tenant: Connection, org_id: uuid.UUID) -> None:
    outbox_id = tenant.execute(
        text("""
            INSERT INTO email_outbox (organisation_id, to_email, template, template_params,
                                      created_at, updated_at)
            VALUES (:o, 'probe@example.test', 'welcome', '{}',
                    now() - interval '1 hour', now() - interval '1 hour')
            RETURNING id
        """),
        {"o": org_id},
    ).scalar_one()
    tenant.execute(text("UPDATE email_outbox SET attempts = 1 WHERE id = :i"), {"i": outbox_id})

    created_at, updated_at = tenant.execute(
        text("SELECT created_at, updated_at FROM email_outbox WHERE id = :i"), {"i": outbox_id}
    ).one()
    assert updated_at > created_at
