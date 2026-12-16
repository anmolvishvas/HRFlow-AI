"""Shared fixtures. Integration tests use real Postgres and Redis (AGENTS §13)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import AppEnv, Settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    # Reads DATABASE_URL, REDIS_URL etc. from the environment (CI services or the local .env).
    return Settings().model_copy(update={"app_env": AppEnv.TEST})


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
