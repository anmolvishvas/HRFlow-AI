import pytest
from pydantic import ValidationError

from app.core.config import AppEnv, Settings

REQUIRED = {
    "APP_ENV": "local",
    "APP_BASE_URL": "http://localhost:5173",
    "DATABASE_URL": "postgresql+psycopg://user:pass@localhost:5432/db",
    "DATABASE_PLATFORM_URL": "postgresql+psycopg://platform:pass@localhost:5432/db",
    "REDIS_URL": "redis://localhost:6379/0",
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in [*REQUIRED, "API_DOCS_ENABLED", "LOG_LEVEL"]:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_refuses_to_start_when_required_variable_missing(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        if name != "DATABASE_URL":
            clean_env.setenv(name, value)
    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_rejects_malformed_values(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("APP_ENV", "prod")
    with pytest.raises(ValidationError, match="app_env"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("env", "expected"),
    [("local", True), ("staging", True), ("production", False)],
)
def test_docs_default_depends_on_environment(
    clean_env: pytest.MonkeyPatch, env: str, expected: bool
) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("APP_ENV", env)
    settings = Settings(_env_file=None)
    assert settings.app_env is AppEnv(env)
    assert settings.docs_enabled is expected
