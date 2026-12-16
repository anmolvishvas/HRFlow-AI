"""The password reset email and its link (FR-AUTH-05; API-13)."""

from urllib.parse import urlsplit

import pytest
from pydantic import AnyHttpUrl

from app.core.config import Settings
from app.modules.auth.service import render_password_reset, reset_url


def test_the_reset_link_carries_the_token_only_in_the_fragment(settings: Settings) -> None:
    app_settings = settings.model_copy(
        update={"app_base_url": AnyHttpUrl("https://hr.example.test/")}
    )
    parts = urlsplit(reset_url(app_settings, "tok_en-123"))
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "hr.example.test",
        "/reset-password",
    )
    assert parts.query == ""
    assert parts.fragment == "token=tok_en-123"


def test_the_reset_email_shows_the_link_and_its_lifetime() -> None:
    email = render_password_reset(
        {"reset_url": "https://hr.example.test/reset-password#token=abc", "expires_in_minutes": 30}
    )
    assert email.subject == "Reset your HRFlow AI password"
    assert "https://hr.example.test/reset-password#token=abc\n" in email.text
    assert "expires in 30 minutes" in email.text


@pytest.mark.parametrize(
    "params",
    [{}, {"reset_url": "https://x.test/r", "expires_in_minutes": 0}, {"expires_in_minutes": 30}],
)
def test_bad_reset_email_parameters_are_rejected(params: dict[str, object]) -> None:
    # A ValueError makes the sender fail the email instead of retrying it.
    with pytest.raises(ValueError, match="validation error"):
        render_password_reset(params)
