"""Email message building and failure classification (API §9.4; AGENTS §8.2)."""

import smtplib
import uuid

import pytest

from app.core.config import Settings
from app.core.email import (
    RenderedEmail,
    build_message,
    failure_summary,
    is_permanent_failure,
)

RECIPIENT = "asha.probe@example.test"


@pytest.fixture
def settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_base_url": "http://localhost:5173",
            "database_url": "postgresql+psycopg://u:p@localhost:5432/db",
            "database_platform_url": "postgresql+psycopg://u:p@localhost:5432/db",
            "redis_url": "redis://localhost:6379/0",
            "jwt_secret": "unit-test-secret-that-is-at-least-32-bytes",
            "smtp_host": "localhost",
            "smtp_port": 1025,
            "smtp_security": "none",
            "email_from": "HRFlow AI <no-reply@mail.example.test>",
        }
    )


def test_message_id_comes_from_the_outbox_id(settings: Settings) -> None:
    outbox_id = uuid.uuid4()
    message = build_message(settings, outbox_id, RECIPIENT, RenderedEmail("Hi", "Body"))

    assert message["Message-ID"] == f"<{outbox_id}@mail.example.test>"
    assert message["From"] == "HRFlow AI <no-reply@mail.example.test>"
    assert message["To"] == RECIPIENT
    assert message["Subject"] == "Hi"
    assert message["Date"] is not None
    assert message.get_content().strip() == "Body"


@pytest.mark.parametrize(
    ("to_email", "subject"),
    [(RECIPIENT, "Hi\r\nBcc: someone@example.test"), (f"{RECIPIENT}\nBcc: x@example.test", "Hi")],
)
def test_headers_cannot_be_injected(settings: Settings, to_email: str, subject: str) -> None:
    with pytest.raises(ValueError, match=r"linefeed|carriage return|newline"):
        build_message(settings, uuid.uuid4(), to_email, RenderedEmail(subject, "Body"))


@pytest.mark.parametrize(
    ("exc", "permanent", "summary"),
    [
        (
            smtplib.SMTPResponseException(550, b"no such user " + RECIPIENT.encode()),
            True,
            "SMTP server replied 550.",
        ),
        (smtplib.SMTPResponseException(451, b"try later"), False, "SMTP server replied 451."),
        (
            smtplib.SMTPRecipientsRefused({RECIPIENT: (550, b"refused")}),
            True,
            "SMTP server refused the recipient.",
        ),
        (
            ConnectionRefusedError(f"cannot reach {RECIPIENT}"),
            False,
            "Could not deliver (ConnectionRefusedError).",
        ),
        (TimeoutError(), False, "Could not deliver (TimeoutError)."),
    ],
)
def test_failures_are_classified_and_summarised_without_data(
    exc: Exception, permanent: bool, summary: str
) -> None:
    assert is_permanent_failure(exc) is permanent
    assert failure_summary(exc) == summary
    assert RECIPIENT not in failure_summary(exc)
