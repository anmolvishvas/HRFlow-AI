"""Demo seed (DATABASE §11.2)."""

import pytest
from sqlalchemy import text

from app.core.config import AppEnv
from app.core.db import PlatformDatabase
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


@pytest.mark.anyio
async def test_seed_creates_the_three_demo_organisations(platform_db: PlatformDatabase) -> None:
    assert await seed_demo_organisations(platform_db) == SeedSummary(created=3, existing=0)
    assert await _slugs(platform_db) == sorted(o.slug for o in DEMO_ORGANISATIONS)


@pytest.mark.anyio
async def test_seed_is_idempotent(platform_db: PlatformDatabase) -> None:
    await seed_demo_organisations(platform_db)
    assert await seed_demo_organisations(platform_db) == SeedSummary(created=0, existing=3)
    assert len(await _slugs(platform_db)) == 3


def test_seed_is_refused_in_production() -> None:
    with pytest.raises(SeedNotAllowed):
        ensure_seed_allowed(AppEnv.PRODUCTION)


@pytest.mark.parametrize("env", [AppEnv.LOCAL, AppEnv.TEST, AppEnv.STAGING])
def test_seed_is_allowed_outside_production(env: AppEnv) -> None:
    ensure_seed_allowed(env)
