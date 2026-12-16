"""Database engine (ARCHITECTURE §6).

Phase 1 provides the engine only. The tenant-context transaction
(`SET LOCAL app.org_id`) and role separation arrive in Phase 2.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        str(settings.database_url),
        pool_size=settings.db_pool_size,
        pool_pre_ping=True,
    )


async def ping_database(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
