"""Database access (ARCHITECTURE §6.2, §6.3; DATABASE §8).

Two separately configured databases, so the role used is always explicit:

- `Database` connects as `hrflow_app`. Every transaction runs inside a tenant
  context; without one, RLS shows no rows (the database fails closed).
- `PlatformDatabase` connects as `hrflow_platform`, for Super Admin queries.
  It has no tenant context and only the grants DATABASE §8.1 lists.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.tenancy import TenantContext

# Platform queries are rare (Super Admin console); a small pool is enough.
PLATFORM_POOL_SIZE = 2

_SET_CONTEXT = text(
    "SELECT set_config('app.org_id', :org_id, true), set_config('app.user_id', :user_id, true)"
)


class Database:
    """The application database (`hrflow_app`)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self, context: TenantContext) -> AsyncIterator[AsyncSession]:
        """Open one transaction scoped to `context`.

        Commits when the block finishes and rolls back if it raises. The
        context is set with `set_config(..., is_local => true)`, the
        parameterised form of `SET LOCAL`.
        """
        async with self._sessions() as session, session.begin():
            await session.execute(
                _SET_CONTEXT,
                {
                    "org_id": str(context.organisation_id),
                    "user_id": str(context.user_id) if context.user_id else "",
                },
            )
            yield session

    @asynccontextmanager
    async def pre_tenant_transaction(self) -> AsyncIterator[AsyncSession]:
        """Open one transaction with no tenant context.

        RLS shows no rows here. It exists only so login and token refresh can
        call the SECURITY DEFINER auth functions (DATABASE §8.5) before the
        organisation is known.
        """
        async with self._sessions() as session, session.begin():
            yield session

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        await self.engine.dispose()


class PlatformDatabase:
    """The platform database (`hrflow_platform`), for Super Admin queries only."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Open one transaction; commits on success, rolls back on error."""
        async with self._sessions() as session, session.begin():
            yield session

    async def dispose(self) -> None:
        await self.engine.dispose()


def create_database(settings: Settings) -> Database:
    return Database(
        create_async_engine(
            str(settings.database_url), pool_size=settings.db_pool_size, pool_pre_ping=True
        )
    )


def create_platform_database(settings: Settings) -> PlatformDatabase:
    return PlatformDatabase(
        create_async_engine(
            str(settings.database_platform_url), pool_size=PLATFORM_POOL_SIZE, pool_pre_ping=True
        )
    )
