"""Typed application settings loaded from environment variables (ARCHITECTURE §11).

The app refuses to start if a required variable is missing or malformed.
Only variables used by code that exists are defined here; later phases add
their own (and update `.env.example` in the same pull request).
"""

from datetime import timedelta
from enum import StrEnum
from functools import lru_cache

from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    app_env: AppEnv
    app_base_url: AnyHttpUrl
    log_level: LogLevel = LogLevel.INFO
    api_docs_enabled: bool | None = Field(
        default=None,
        description="Defaults to true in local, test and staging; false in production.",
    )

    database_url: PostgresDsn  # hrflow_app
    database_platform_url: PostgresDsn  # hrflow_platform (Super Admin queries)
    redis_url: RedisDsn
    db_pool_size: int = Field(default=10, ge=1, le=50)

    # ARCHITECTURE §7.1, API §12. HS256 secret: at least 32 random bytes (A-05).
    jwt_secret: SecretStr
    access_token_ttl_min: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=30)

    @field_validator("jwt_secret")
    @classmethod
    def _jwt_secret_is_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must be at least 32 bytes")
        return value

    @property
    def access_token_ttl(self) -> timedelta:
        return timedelta(minutes=self.access_token_ttl_min)

    @property
    def refresh_token_ttl(self) -> timedelta:
        return timedelta(days=self.refresh_token_ttl_days)

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env is not AppEnv.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    # Values come from the environment (and `.env` locally); pydantic validates them.
    return Settings()
