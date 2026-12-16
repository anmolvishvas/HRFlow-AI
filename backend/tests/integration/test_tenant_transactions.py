"""Tenant-context transactions (ARCHITECTURE §6.2, DATABASE §8.2)."""

import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.db import Database, PlatformDatabase
from app.core.tenancy import TenantContext
from tests.conftest import DatabaseUrls

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("migrated_database", "clean_database")]


class _Boom(Exception):
    pass


@pytest.fixture
async def database(database_urls: DatabaseUrls) -> AsyncIterator[Database]:
    # One pooled connection, so consecutive transactions reuse the same session.
    db = Database(create_async_engine(database_urls.app, pool_size=1, max_overflow=0))
    yield db
    await db.dispose()


@pytest.fixture
async def platform_db(database_urls: DatabaseUrls) -> AsyncIterator[PlatformDatabase]:
    db = PlatformDatabase(create_async_engine(database_urls.platform))
    yield db
    await db.dispose()


async def _create_organisation(platform_db: PlatformDatabase, slug: str) -> uuid.UUID:
    async with platform_db.transaction() as session:
        result = await session.execute(
            text("INSERT INTO organisations (name, slug) VALUES (:name, :slug) RETURNING id"),
            {"name": f"Org {slug}", "slug": slug},
        )
        org_id: uuid.UUID = result.scalar_one()
    return org_id


async def _context_on_pooled_connection(database: Database) -> tuple[object, object]:
    async with database.engine.connect() as connection:
        row = (await connection.execute(text("SELECT app_current_org(), app_current_user()"))).one()
    return row[0], row[1]


async def test_transaction_sets_organisation_and_user(database: Database) -> None:
    context = TenantContext(organisation_id=uuid.uuid4(), user_id=uuid.uuid4())
    async with database.transaction(context) as session:
        row = (await session.execute(text("SELECT app_current_org(), app_current_user()"))).one()
    assert (row[0], row[1]) == (context.organisation_id, context.user_id)


async def test_system_context_has_no_user(database: Database) -> None:
    async with database.transaction(TenantContext(organisation_id=uuid.uuid4())) as session:
        assert (await session.execute(text("SELECT app_current_user()"))).scalar() is None


async def test_transaction_sees_only_its_own_organisation(
    database: Database, platform_db: PlatformDatabase
) -> None:
    org_a = await _create_organisation(platform_db, "org-a")
    await _create_organisation(platform_db, "org-b")
    async with database.transaction(TenantContext(organisation_id=org_a)) as session:
        ids = set((await session.execute(text("SELECT id FROM organisations"))).scalars())
    assert ids == {org_a}


async def test_context_is_cleared_after_commit(database: Database) -> None:
    async with database.transaction(TenantContext(uuid.uuid4(), uuid.uuid4())):
        pass
    assert await _context_on_pooled_connection(database) == (None, None)


async def test_context_is_cleared_and_error_propagates_after_rollback(database: Database) -> None:
    with pytest.raises(_Boom):
        async with database.transaction(TenantContext(uuid.uuid4(), uuid.uuid4())):
            raise _Boom
    assert await _context_on_pooled_connection(database) == (None, None)


async def test_platform_transaction_has_no_tenant_context_and_sees_all(
    platform_db: PlatformDatabase,
) -> None:
    org_a = await _create_organisation(platform_db, "org-a")
    org_b = await _create_organisation(platform_db, "org-b")
    async with platform_db.transaction() as session:
        assert (await session.execute(text("SELECT app_current_org()"))).scalar() is None
        ids = set((await session.execute(text("SELECT id FROM organisations"))).scalars())
    assert ids == {org_a, org_b}


async def _insert_organisation_then_fail(platform_db: PlatformDatabase) -> None:
    async with platform_db.transaction() as session:
        await session.execute(
            text("INSERT INTO organisations (name, slug) VALUES ('Org X', 'org-x')")
        )
        raise _Boom


async def test_platform_transaction_rolls_back_on_error(platform_db: PlatformDatabase) -> None:
    with pytest.raises(_Boom):
        await _insert_organisation_then_fail(platform_db)
    async with platform_db.transaction() as session:
        assert (await session.execute(text("SELECT count(*) FROM organisations"))).scalar() == 0
