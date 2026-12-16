"""Request and response bodies for the auth endpoints (API §5.1)."""

from typing import Literal

from pydantic import BaseModel, Field

from app.core.security import MAX_PASSWORD_LENGTH


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


# Password fields are bounded only to limit input size; the service applies the
# policy (FR-AUTH-01), so policy failures carry its stable codes (API §2.7).
PASSWORD_INPUT_MAX = 1024


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)
    new_password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)


class PasswordResetEmail(BaseModel):
    """`email_outbox.template_params` for the `password_reset` template (API §9.4)."""

    reset_url: str = Field(min_length=1, max_length=500)
    expires_in_minutes: int = Field(ge=1)


class TokenResponse(BaseModel):
    """The access token for the SPA to keep in memory (ARCHITECTURE §7.1)."""

    access_token: str
    # The OAuth 2.0 token type name (RFC 6750), not a secret.
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = Field(description="Seconds until the access token expires")
