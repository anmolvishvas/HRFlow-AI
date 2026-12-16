"""Demo tenants for `make seed` (local and staging only; DATABASE §11.2).

The organisations are fictional and fixed, so every run produces the same
data. Later phases add users, employees and history for them through their
services, using a fixed random seed for generated values.
"""

from dataclasses import dataclass

from sqlalchemy import text

from app.core.config import AppEnv
from app.core.db import PlatformDatabase


@dataclass(frozen=True, slots=True)
class DemoOrganisation:
    name: str
    slug: str


DEMO_ORGANISATIONS: tuple[DemoOrganisation, ...] = (
    DemoOrganisation(name="Kestrel Works Demo", slug="kestrel-works-demo"),
    DemoOrganisation(name="Marigold Health Demo", slug="marigold-health-demo"),
    DemoOrganisation(name="Tidewater Logistics Demo", slug="tidewater-logistics-demo"),
)


@dataclass(frozen=True, slots=True)
class SeedSummary:
    created: int
    existing: int


class SeedNotAllowed(Exception):
    """Raised when the seed is run in an environment that must hold no demo data."""


def ensure_seed_allowed(app_env: AppEnv) -> None:
    if app_env is AppEnv.PRODUCTION:
        raise SeedNotAllowed("Demo data is never loaded in production")


async def seed_demo_organisations(platform_db: PlatformDatabase) -> SeedSummary:
    """Create the demo organisations that do not exist yet. Safe to run repeatedly.

    Organisations are created with the platform role, as the Super Admin
    service will create them (DATABASE §8.1).
    """
    created = 0
    async with platform_db.transaction() as session:
        for organisation in DEMO_ORGANISATIONS:
            result = await session.execute(
                text("""
                    INSERT INTO organisations (name, slug) VALUES (:name, :slug)
                    ON CONFLICT (slug) DO NOTHING
                    RETURNING id
                """),
                {"name": organisation.name, "slug": organisation.slug},
            )
            if result.scalar_one_or_none() is not None:
                created += 1
    return SeedSummary(created=created, existing=len(DEMO_ORGANISATIONS) - created)
