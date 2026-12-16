"""Audit entries are written in the caller's transaction (ARCHITECTURE §4.4, FR-AUD-01/03)."""

import uuid

import pytest
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import AuditActor, AuditOutcome, AuditSource
from app.core.db import Database, PlatformDatabase
from app.core.tenancy import TenantContext

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("clean_database")]


class _Boom(Exception):
    pass


@pytest.fixture
async def org_id(platform_db: PlatformDatabase) -> uuid.UUID:
    async with platform_db.transaction() as session:
        result = await session.execute(
            text("INSERT INTO organisations (name, slug) VALUES ('Org A', 'org-a') RETURNING id")
        )
        new_id: uuid.UUID = result.scalar_one()
    return new_id


async def _create_user(session: AsyncSession) -> uuid.UUID:
    result = await session.execute(
        text("""
            INSERT INTO users (organisation_id, email, status)
            VALUES (app_current_org(), :email, 'active') RETURNING id
        """),
        {"email": f"user-{uuid.uuid4().hex[:12]}@example.test"},
    )
    user_id: uuid.UUID = result.scalar_one()
    return user_id


async def _audit_rows(database: Database, org_id: uuid.UUID) -> list[dict[str, object]]:
    async with database.transaction(TenantContext(org_id)) as session:
        result = await session.execute(text("SELECT * FROM audit_logs ORDER BY id"))
        return [dict(row) for row in result.mappings()]


async def test_record_writes_an_entry_for_the_context_organisation(
    database: Database, org_id: uuid.UUID
) -> None:
    structlog.contextvars.bind_contextvars(request_id="req-audit-0001")
    try:
        async with database.transaction(TenantContext(org_id)) as session:
            user_id = await _create_user(session)
            await audit.record(
                session,
                actor=AuditActor(user_id=user_id, roles=("hr_manager",)),
                action="employee.update",
                entity_type="employee",
                entity_id=user_id,
                changes={"grade": {"old": "L2", "new": "L3"}},
            )
    finally:
        structlog.contextvars.clear_contextvars()

    [row] = await _audit_rows(database, org_id)
    assert row["organisation_id"] == org_id
    assert row["actor_user_id"] == user_id
    assert row["actor_roles"] == ["hr_manager"]
    assert row["source"] == "human"
    assert row["action"] == "employee.update"
    assert row["entity_id"] == str(user_id)
    assert row["outcome"] == "success"
    assert row["changes"] == {"grade": {"old": "L2", "new": "L3"}}
    assert row["request_id"] == "req-audit-0001"


async def test_system_actor_and_denied_outcome_are_recorded(
    database: Database, org_id: uuid.UUID
) -> None:
    async with database.transaction(TenantContext(org_id)) as session:
        await audit.record(
            session,
            actor=audit.SYSTEM_ACTOR,
            action="leave.accrue",
            entity_type="leave_ledger",
            entity_id=None,
            outcome=AuditOutcome.DENIED,
        )
    [row] = await _audit_rows(database, org_id)
    assert (row["actor_user_id"], row["actor_roles"], row["source"]) == (None, [], "system")
    assert (row["outcome"], row["changes"], row["request_id"]) == ("denied", None, None)


async def _change_then_fail(database: Database, org_id: uuid.UUID) -> None:
    async with database.transaction(TenantContext(org_id)) as session:
        await audit.record(
            session,
            actor=AuditActor(user_id=None, source=AuditSource.AUTOMATION),
            action="employee.update",
            entity_type="employee",
            entity_id="x",
        )
        raise _Boom


async def test_entry_rolls_back_with_the_change(database: Database, org_id: uuid.UUID) -> None:
    with pytest.raises(_Boom):
        await _change_then_fail(database, org_id)
    assert await _audit_rows(database, org_id) == []


async def test_sensitive_values_are_never_stored(database: Database, org_id: uuid.UUID) -> None:
    changes = audit.summarise_changes(
        {"bank_account": "111122223333", "grade": "L2"},
        {"bank_account": "999988887777", "grade": "L3"},
        sensitive={"bank_account"},
    )
    async with database.transaction(TenantContext(org_id)) as session:
        await audit.record(
            session,
            actor=audit.SYSTEM_ACTOR,
            action="employee.update",
            entity_type="employee",
            entity_id="x",
            changes=changes,
        )
    async with database.transaction(TenantContext(org_id)) as session:
        stored = (await session.execute(text("SELECT changes::text FROM audit_logs"))).scalar_one()
    assert "111122223333" not in stored
    assert "999988887777" not in stored
    assert '"bank_account": "changed"' in stored
