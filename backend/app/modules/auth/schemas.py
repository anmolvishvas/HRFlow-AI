"""Request and response bodies for the auth endpoints (API §5.1)."""

from typing import Literal

from pydantic import BaseModel, Field

from app.core.security import MAX_PASSWORD_LENGTH


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class TokenResponse(BaseModel):
    """The access token for the SPA to keep in memory (ARCHITECTURE §7.1)."""

    access_token: str
    # The OAuth 2.0 token type name (RFC 6750), not a secret.
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = Field(description="Seconds until the access token expires")
