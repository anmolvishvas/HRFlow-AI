"""Typed application settings loaded from environment variables (ARCHITECTURE §11).

The app refuses to start if a required variable is missing or malformed.
Only variables used by code that exists are defined here; later phases add
their own (and update `.env.example` in the same pull request).
"""

from datetime import timedelta
from enum import StrEnum
from functools import lru_cache

from pydantic import (
    AnyHttpUrl,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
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


class SmtpSecurity(StrEnum):
    STARTTLS = "starttls"
    TLS = "tls"
    # Plain SMTP, for Mailpit in local development and tests only.
    NONE = "none"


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
    # FR-AUTH-04/05: invite links expire after 72 hours, reset links after 30 minutes.
    invite_token_ttl_hours: int = Field(default=72, ge=1, le=168)
    reset_token_ttl_min: int = Field(default=30, ge=5, le=120)

    # API §9.4, §12: any SMTP relay (API-07); Mailpit locally.
    smtp_host: str = Field(min_length=1)
    smtp_port: int = Field(ge=1, le=65535)
    smtp_security: SmtpSecurity = SmtpSecurity.STARTTLS
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    email_from: str = Field(min_length=3, max_length=254)

    @field_validator("jwt_secret")
    @classmethod
    def _jwt_secret_is_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must be at least 32 bytes")
        return value

    @model_validator(mode="after")
    def _smtp_is_encrypted_outside_development(self) -> "Settings":
        if self.smtp_security is SmtpSecurity.NONE and self.app_env in (
            AppEnv.STAGING,
            AppEnv.PRODUCTION,
        ):
            raise ValueError("SMTP_SECURITY=none is allowed only in local and test")
        return self

    @property
    def access_token_ttl(self) -> timedelta:
        return timedelta(minutes=self.access_token_ttl_min)

    @property
    def refresh_token_ttl(self) -> timedelta:
        return timedelta(days=self.refresh_token_ttl_days)

    @property
    def invite_token_ttl(self) -> timedelta:
        return timedelta(hours=self.invite_token_ttl_hours)

    @property
    def reset_token_ttl(self) -> timedelta:
        return timedelta(minutes=self.reset_token_ttl_min)

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env is not AppEnv.PRODUCTION


@lru_cache
class BootstrapSettings(BaseSettings):
    """The first Super Admin, read only by `python -m app.seed.bootstrap` (API §12).

    Remove both variables once the bootstrap has run; the password is temporary,
    because the Super Admin must change it at first sign-in (DB-14).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    bootstrap_superadmin_email: str = Field(
        min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    bootstrap_superadmin_password: SecretStr


def get_settings() -> Settings:
    # Values come from the environment (and `.env` locally); pydantic validates them.
    return Settings()
