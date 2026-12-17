"""The invite email and its link (FR-AUTH-04; API-13, API-14)."""

from urllib.parse import urlsplit

import pytest
from pydantic import AnyHttpUrl

from app.core.config import Settings
from app.modules.auth.service import invite_url, render_invite


def test_the_invite_link_carries_the_token_only_in_the_fragment(settings: Settings) -> None:
    app_settings = settings.model_copy(
        update={"app_base_url": AnyHttpUrl("https://hr.example.test/")}
    )
    parts = urlsplit(invite_url(app_settings, "tok_en-123"))
    assert (parts.netloc, parts.path, parts.query) == ("hr.example.test", "/accept-invite", "")
    assert parts.fragment == "token=tok_en-123"


def test_the_invite_email_names_the_organisation_and_the_link_lifetime() -> None:
    email = render_invite(
        {
            "organisation_name": "Northwind Labs",
            "invite_url": "https://hr.example.test/accept-invite#token=abc",
            "expires_in_hours": 72,
        }
    )
    assert email.subject == "You're invited to Northwind Labs on HRFlow AI"
    assert "https://hr.example.test/accept-invite#token=abc\n" in email.text
    assert "expires in 72 hours" in email.text


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"organisation_name": "", "invite_url": "https://x.test/a", "expires_in_hours": 72},
        {"organisation_name": "Org", "invite_url": "https://x.test/a", "expires_in_hours": 0},
    ],
)
def test_bad_invite_email_parameters_are_rejected(params: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="validation error"):
        render_invite(params)
