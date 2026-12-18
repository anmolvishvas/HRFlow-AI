"""Demo seed (DATABASE §11.2)."""

import pytest
from sqlalchemy import text

from app.core.config import AppEnv
from app.core.db import Database, PlatformDatabase
from app.core.tenancy import TenantContext
from app.modules.organisation.service import OrganisationDeps
from app.seed.demo import (
    DEMO_ORGANISATIONS,
    SeedNotAllowed,
    SeedSummary,
    ensure_seed_allowed,
    seed_demo_organisations,
)

pytestmark = pytest.mark.usefixtures("clean_database")


async def _slugs(platform_db: PlatformDatabase) -> list[str]:
    async with platform_db.transaction() as session:
        result = await session.execute(text("SELECT slug::text FROM organisations ORDER BY slug"))
        return list(result.scalars())


async def _settings_count(platform_db: PlatformDatabase, database: Database) -> int:
    async with platform_db.transaction() as session:
        ids = list((await session.execute(text("SELECT id FROM organisations"))).scalars())
    count = 0
    for organisation_id in ids:
        async with database.transaction(TenantContext(organisation_id)) as session:
            query = text("SELECT count(*) FROM organisation_settings")
            count += (await session.execute(query)).scalar_one()
    return count


@pytest.mark.anyio
async def test_seed_creates_the_three_demo_organisations(
    platform_db: PlatformDatabase, database: Database
) -> None:
    summary = await seed_demo_organisations(platform_db, OrganisationDeps(db=database))

    assert summary == SeedSummary(created=3, existing=0)
    assert await _slugs(platform_db) == sorted(o.slug for o in DEMO_ORGANISATIONS)
    assert await _settings_count(platform_db, database) == 3  # tenant defaults


@pytest.mark.anyio
async def test_seed_is_idempotent(platform_db: PlatformDatabase, database: Database) -> None:
    deps = OrganisationDeps(db=database)
    await seed_demo_organisations(platform_db, deps)
    assert await seed_demo_organisations(platform_db, deps) == SeedSummary(created=0, existing=3)
    assert len(await _slugs(platform_db)) == 3
    assert await _settings_count(platform_db, database) == 3


def test_seed_is_refused_in_production() -> None:
    with pytest.raises(SeedNotAllowed):
        ensure_seed_allowed(AppEnv.PRODUCTION)


@pytest.mark.parametrize("env", [AppEnv.LOCAL, AppEnv.TEST, AppEnv.STAGING])
def test_seed_is_allowed_outside_production(env: AppEnv) -> None:
    ensure_seed_allowed(env)
