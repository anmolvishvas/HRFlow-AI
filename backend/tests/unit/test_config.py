import pytest
from pydantic import ValidationError

from app.core.config import AppEnv, Settings

REQUIRED = {
    "APP_ENV": "local",
    "APP_BASE_URL": "http://localhost:5173",
    "DATABASE_URL": "postgresql+psycopg://user:pass@localhost:5432/db",
    "DATABASE_PLATFORM_URL": "postgresql+psycopg://platform:pass@localhost:5432/db",
    "REDIS_URL": "redis://localhost:6379/0",
    "JWT_SECRET": "unit-test-secret-that-is-at-least-32-bytes",
    "FIELD_ENCRYPTION_KEYS": "1:dW5pdC10ZXN0LWZpZWxkLWtleS1ub3QtcmVhbC0xMjM=",
    "FIELD_ENCRYPTION_ACTIVE_KEY_ID": "1",
    "SMTP_HOST": "localhost",
    "SMTP_PORT": "1025",
    "EMAIL_FROM": "HRFlow AI <no-reply@example.test>",
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    optional = [
        "API_DOCS_ENABLED",
        "LOG_LEVEL",
        "SMTP_SECURITY",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "RESET_TOKEN_TTL_MIN",
        "INVITE_TOKEN_TTL_HOURS",
    ]
    for name in [*REQUIRED, *optional]:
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


def test_rejects_short_jwt_secret(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("JWT_SECRET", "x" * 31)
    with pytest.raises(ValidationError, match="at least 32 bytes") as raised:
        Settings(_env_file=None)
    assert "x" * 31 not in str(raised.value)


def test_jwt_secret_is_hidden_from_repr(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    settings = Settings(_env_file=None)
    assert REQUIRED["JWT_SECRET"] not in repr(settings)
    assert settings.access_token_ttl.total_seconds() == 15 * 60


@pytest.mark.parametrize(
    ("env", "allowed"),
    [("local", True), ("test", True), ("staging", False), ("production", False)],
)
def test_plain_smtp_only_in_local_and_test(
    clean_env: pytest.MonkeyPatch, env: str, allowed: bool
) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("APP_ENV", env)
    clean_env.setenv("SMTP_SECURITY", "none")
    if allowed:
        assert Settings(_env_file=None).smtp_security.value == "none"
    else:
        with pytest.raises(ValidationError, match="SMTP_SECURITY=none"):
            Settings(_env_file=None)


def test_smtp_defaults_to_starttls_and_hides_its_password(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("APP_ENV", "production")
    clean_env.setenv("SMTP_PASSWORD", "unit-test-smtp-password")
    settings = Settings(_env_file=None)
    assert settings.smtp_security.value == "starttls"
    assert "unit-test-smtp-password" not in repr(settings)


def test_reset_links_last_30_minutes_by_default_and_at_most_two_hours(
    clean_env: pytest.MonkeyPatch,
) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    assert Settings(_env_file=None).reset_token_ttl.total_seconds() == 30 * 60
    clean_env.setenv("RESET_TOKEN_TTL_MIN", "121")
    with pytest.raises(ValidationError, match="reset_token_ttl_min"):
        Settings(_env_file=None)


def test_invite_links_last_72_hours_by_default_and_at_most_a_week(
    clean_env: pytest.MonkeyPatch,
) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    assert Settings(_env_file=None).invite_token_ttl.total_seconds() == 72 * 3600
    clean_env.setenv("INVITE_TOKEN_TTL_HOURS", "169")
    with pytest.raises(ValidationError, match="invite_token_ttl_hours"):
        Settings(_env_file=None)


def test_field_encryption_keys_are_checked_and_hidden(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    settings = Settings(_env_file=None)
    assert settings.field_encryption_key_map[1] == b"unit-test-field-key-not-real-123"
    assert REQUIRED["FIELD_ENCRYPTION_KEYS"] not in repr(settings)

    clean_env.setenv("FIELD_ENCRYPTION_ACTIVE_KEY_ID", "2")
    with pytest.raises(ValidationError, match="must name a key"):
        Settings(_env_file=None)

    clean_env.setenv("FIELD_ENCRYPTION_KEYS", "1:c2hvcnQ=")
    with pytest.raises(ValidationError, match="a key is 32 bytes") as raised:
        Settings(_env_file=None)
    assert "c2hvcnQ=" not in str(raised.value)
