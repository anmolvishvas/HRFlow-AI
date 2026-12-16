"""Shared fixtures. Integration tests use real Postgres and Redis (AGENTS §13).

Tests always run against "<name>_test" databases, never the development
database, because fixtures truncate every table between tests.
"""

import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import PostgresDsn
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import AppEnv, Settings
from app.core.db import Database, PlatformDatabase
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent


def as_test_database(url: str) -> str:
    """Return the URL with its database renamed to "<name>_test" (unchanged if it already is)."""
    parsed = make_url(url)
    database = parsed.database or ""
    if not database.endswith("_test"):
        parsed = parsed.set(database=f"{database}_test")
    return parsed.render_as_string(hide_password=False)


def _required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} must be set for database tests (see .env.example)")
    return value


@dataclass(frozen=True)
class DatabaseUrls:
    app: str
    owner: str
    platform: str


@pytest.fixture(scope="session")
def database_urls() -> DatabaseUrls:
    return DatabaseUrls(
        app=as_test_database(_required_env("DATABASE_URL")),
        owner=as_test_database(_required_env("DATABASE_MIGRATION_URL")),
        platform=as_test_database(_required_env("DATABASE_PLATFORM_URL")),
    )


@pytest.fixture(scope="session")
def migrated_database(database_urls: DatabaseUrls) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_urls.owner.replace("%", "%%"))
    command.upgrade(config, "head")


def _engine(url: str) -> Iterator[Engine]:
    engine = create_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def owner_engine(database_urls: DatabaseUrls, migrated_database: None) -> Iterator[Engine]:
    yield from _engine(database_urls.owner)


@pytest.fixture(scope="session")
def app_engine(database_urls: DatabaseUrls, migrated_database: None) -> Iterator[Engine]:
    yield from _engine(database_urls.app)


@pytest.fixture(scope="session")
def platform_engine(database_urls: DatabaseUrls, migrated_database: None) -> Iterator[Engine]:
    yield from _engine(database_urls.platform)


@pytest.fixture
async def database(database_urls: DatabaseUrls, migrated_database: None) -> AsyncIterator[Database]:
    # One pooled connection, so consecutive transactions reuse the same session
    # and a leaked tenant context would show.
    db = Database(create_async_engine(database_urls.app, pool_size=1, max_overflow=0))
    yield db
    await db.dispose()


@pytest.fixture
async def platform_db(
    database_urls: DatabaseUrls, migrated_database: None
) -> AsyncIterator[PlatformDatabase]:
    db = PlatformDatabase(create_async_engine(database_urls.platform))
    yield db
    await db.dispose()


@pytest.fixture
def clean_database(owner_engine: Engine) -> Iterator[None]:
    """Empty every application table after the test (the owner may TRUNCATE despite RLS)."""
    yield
    with owner_engine.begin() as connection:
        tables = connection.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).scalars()
        names = ", ".join(f'"{name}"' for name in tables)
        if names:
            connection.execute(text(f"TRUNCATE {names} CASCADE"))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(database_urls: DatabaseUrls) -> Settings:
    # Reads the other values (REDIS_URL...) from the environment (CI or the local .env).
    return Settings().model_copy(
        update={
            "app_env": AppEnv.TEST,
            "database_url": PostgresDsn(database_urls.app),
            "database_platform_url": PostgresDsn(database_urls.platform),
        }
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
