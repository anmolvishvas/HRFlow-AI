"""Request and response bodies for the platform endpoints (API §14)."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.core.email import EMAIL_PATTERN

# DATABASE §5.1: `organisations.slug` and `name` CHECK constraints.
SLUG_PATTERN = r"^[a-z0-9-]{3,40}$"


class TenantStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class TenantSort(StrEnum):
    CREATED_AT = "created_at"
    CREATED_AT_DESC = "-created_at"
    NAME = "name"
    NAME_DESC = "-name"


class CreateTenantRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(pattern=SLUG_PATTERN)
    admin_email: str = Field(
        min_length=3,
        max_length=254,
        pattern=EMAIL_PATTERN,
        description="The first Org Admin, who is emailed an invite",
    )


class UpdateTenantRequest(BaseModel):
    status: TenantStatus


class TenantSummary(BaseModel):
    """Tenant metadata only: no personal data (PRD §4, FR-AUTH-11)."""

    id: uuid.UUID
    name: str
    slug: str
    status: TenantStatus
    active_users: int
    invited_users: int
    created_at: datetime
    updated_at: datetime
