"""Entry point for `make seed`: `python -m app.seed`."""

import asyncio

import structlog

from app.core.config import get_settings
from app.core.db import create_database, create_platform_database
from app.core.logging import configure_logging
from app.modules.organisation.service import OrganisationDeps
from app.seed.demo import ensure_seed_allowed, seed_demo_organisations


async def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    ensure_seed_allowed(settings.app_env)
    platform_db = create_platform_database(settings)
    db = create_database(settings)
    try:
        summary = await seed_demo_organisations(platform_db, OrganisationDeps(db=db))
    finally:
        await db.dispose()
        await platform_db.dispose()
    structlog.get_logger("seed").info(
        "demo_organisations_seeded", created=summary.created, existing=summary.existing
    )


if __name__ == "__main__":
    asyncio.run(main())
