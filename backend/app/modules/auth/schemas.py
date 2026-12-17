"""Request and response bodies for the auth endpoints (API §5.1)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.permissions import TENANT_ROLES, Role, Scope
from app.core.security import MAX_PASSWORD_LENGTH

# A light shape check; the invite email itself proves the address works.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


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


def _tenant_roles_once_each(roles: list[Role]) -> list[Role]:
    if not set(roles) <= TENANT_ROLES:
        raise ValueError("Only organisation roles can be granted.")
    if len(set(roles)) != len(roles):
        raise ValueError("List each role once.")
    return roles


class InviteUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    roles: list[Role] = Field(min_length=1, max_length=len(TENANT_ROLES))

    _roles = field_validator("roles")(_tenant_roles_once_each)


class UserStatus(StrEnum):
    """Matches the CHECK on `users.status` (DATABASE §5.1)."""

    INVITED = "invited"
    ACTIVE = "active"
    DEACTIVATED = "deactivated"


class UserSort(StrEnum):
    CREATED_AT = "created_at"
    CREATED_AT_DESC = "-created_at"
    EMAIL = "email"
    EMAIL_DESC = "-email"


class UserSummary(BaseModel):
    """A user in the organisation's user list (API §5.1)."""

    id: uuid.UUID
    email: str
    status: UserStatus
    roles: list[Role]
    last_login_at: datetime | None
    created_at: datetime
    version: int = Field(description="Send back with role changes (API-16)")


class ReplaceRolesRequest(BaseModel):
    roles: list[Role] = Field(min_length=1, max_length=len(TENANT_ROLES))
    version: int = Field(ge=1)

    _roles = field_validator("roles")(_tenant_roles_once_each)


class InvitedUser(BaseModel):
    id: uuid.UUID
    email: str
    status: str
    roles: list[Role]


class InviteDetails(BaseModel):
    """What the accept-invite page shows before the user sets a password."""

    email: str
    organisation_name: str


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)


class InviteEmail(BaseModel):
    """`email_outbox.template_params` for the `invite` template (API §9.4)."""

    organisation_name: str = Field(min_length=1, max_length=200)
    invite_url: str = Field(min_length=1, max_length=500)
    expires_in_hours: int = Field(ge=1)


class OrganisationSummary(BaseModel):
    id: uuid.UUID
    name: str


class PrivacyStatus(BaseModel):
    notice_version: str
    acknowledged: bool
    acknowledged_at: datetime | None


class MeResponse(BaseModel):
    """The signed-in user (API §5.1). `permissions` are for display only: the server
    checks every call."""

    id: uuid.UUID
    email: str
    status: str
    organisation: OrganisationSummary | None = Field(description="Null for a Super Admin")
    roles: list[Role]
    permissions: dict[str, list[Scope]]
    employee_id: uuid.UUID | None = Field(
        description="The linked employee record; always null until the employees module"
    )
    privacy_notice: PrivacyStatus | None = Field(
        description="Null for a Super Admin, who has no privacy gate (API-17)"
    )
    password_change_required: bool = Field(
        description="True until a bootstrap Super Admin changes their first password (DB-14)"
    )


class PrivacyNotice(BaseModel):
    version: str
    body: str = Field(description="Markdown; render with the sanitising renderer")
    acknowledged_at: datetime | None


class AcknowledgeNoticeRequest(BaseModel):
    notice_version: str = Field(min_length=1, max_length=40)


class TokenResponse(BaseModel):
    """The access token for the SPA to keep in memory (ARCHITECTURE §7.1)."""

    access_token: str
    # The OAuth 2.0 token type name (RFC 6750), not a secret.
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = Field(description="Seconds until the access token expires")
