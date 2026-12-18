"""Request and response bodies for organisation settings (API §5.2; DATABASE §5.1)."""

import uuid
from datetime import datetime
from enum import StrEnum
from functools import cache
from typing import Annotated, ClassVar
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
)

# Ten years: longer than any default in DATABASE §9.6, so a typo cannot keep data forever.
MAX_RETENTION_DAYS = 3660
# DATABASE §9.6: audit logs are kept for at least one year.
MIN_AUDIT_LOG_DAYS = 365
MINUTES_PER_DAY = 1440


class LopProrationMethod(StrEnum):
    """How a month's loss-of-pay days are prorated (FR-PAY-04)."""

    CALENDAR_DAYS = "calendar_days"
    WORKING_DAYS = "working_days"


@cache
def _time_zones() -> frozenset[str]:
    return frozenset(available_timezones())


def _known_time_zone(value: str) -> str:
    if value not in _time_zones():
        raise ValueError("Use an IANA time zone name, such as Asia/Kolkata.")
    return value


def _distinct_sorted(days: list[int]) -> list[int]:
    if len(set(days)) != len(days):
        raise ValueError("Each working day may appear only once.")
    return sorted(days)


TimeZone = Annotated[str, AfterValidator(_known_time_zone)]
Month = Annotated[int, Field(ge=1, le=12)]
# ISO weekdays: 1 is Monday, 7 is Sunday.
WorkingDays = Annotated[
    list[Annotated[int, Field(ge=1, le=7)]],
    Field(min_length=1, max_length=7),
    AfterValidator(_distinct_sorted),
]
DayMinutes = Annotated[int, Field(ge=1, le=MINUTES_PER_DAY)]
RetentionDays = Annotated[int, Field(ge=1, le=MAX_RETENTION_DAYS)]


class RetentionSettings(BaseModel):
    """Days each category is kept before the daily purge acts (DATABASE §9.6).

    The defaults are the §9.6 starting values (DB-07), which are assumptions, not
    legal advice.
    """

    model_config = ConfigDict(extra="forbid")

    rejected_candidates: RetentionDays = 180
    exited_employee_restricted_data: RetentionDays = 2922  # 8 years
    llm_debug_bodies: RetentionDays = 7
    llm_call_logs: RetentionDays = 365
    audit_logs: Annotated[int, Field(ge=MIN_AUDIT_LOG_DAYS, le=MAX_RETENTION_DAYS)] = 730
    copilot_conversations: RetentionDays = 365
    sent_emails: RetentionDays = 30
    read_notifications: RetentionDays = 180
    attrition_scores: RetentionDays = 365
    finished_background_jobs: RetentionDays = 90
    expired_tokens: RetentionDays = 30


class OrganisationSettings(BaseModel):
    """The tenant's working settings. AI settings are separate (API §6.1)."""

    timezone: str
    currency: str = Field(description="Always INR in the MVP")
    financial_year_start_month: int
    leave_year_start_month: int
    working_days: list[int] = Field(description="ISO weekdays: 1 is Monday, 7 is Sunday")
    full_day_min_minutes: int
    half_day_min_minutes: int
    lop_proration_method: LopProrationMethod
    retention_days: RetentionSettings
    updated_at: datetime


class UpdateOrganisationSettingsRequest(BaseModel):
    """Fields to change; any left out keep their value. `retention_days` is replaced
    whole. Every column is NOT NULL, so `null` is refused rather than read as "keep"."""

    timezone: TimeZone | None = None
    financial_year_start_month: Month | None = None
    leave_year_start_month: Month | None = None
    working_days: WorkingDays | None = None
    full_day_min_minutes: DayMinutes | None = None
    half_day_min_minutes: DayMinutes | None = None
    lop_proration_method: LopProrationMethod | None = None
    retention_days: RetentionSettings | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("A value is required; leave the field out to keep it.")
        return value


# --- Departments, designations and locations (API §5.2; DATABASE §5.2) -------------

# ISO 3166-2:IN subdivision codes without the `IN-` prefix (DB-17): 28 states and
# 8 union territories, as updated by ISO in 2023 (CG, TS, UK). To be checked
# against the ISO Online Browsing Platform before payroll uses it (PRD R-05).
INDIAN_STATE_CODES = frozenset(
    {
        "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DH", "DL", "GA", "GJ", "HP",
        "HR", "JH", "JK", "KA", "KL", "LA", "LD", "MH", "ML", "MN", "MP", "MZ",
        "NL", "OD", "PB", "PY", "RJ", "SK", "TN", "TR", "TS", "UK", "UP", "WB",
    }
)  # fmt: skip


def _clean_text(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Enter a value.")
    return cleaned


def _known_state(value: str) -> str:
    if value not in INDIAN_STATE_CODES:
        raise ValueError("Use an Indian state or union territory code, such as GJ.")
    return value


# Whitespace is collapsed before the length check, so "  " is empty (DATABASE §5.2).
Name = Annotated[str, AfterValidator(_clean_text), Field(min_length=1, max_length=120)]
Code = Annotated[str, AfterValidator(_clean_text), Field(min_length=1, max_length=20)]
Level = Annotated[int, Field(ge=1, le=20, description="Seniority, 1 to 20")]
StateCode = Annotated[
    str,
    AfterValidator(_known_state),
    Field(description="ISO 3166-2:IN code without the IN- prefix, such as GJ"),
]


class _Update(BaseModel):
    """A PATCH body: fields left out keep their value. Only optional columns may be
    cleared with `null`; the fields named in `required` may not."""

    required: ClassVar[tuple[str, ...]] = ()

    @field_validator("*", mode="before")
    @classmethod
    def _required_not_null(cls, value: object, info: ValidationInfo) -> object:
        if value is None and info.field_name in cls.required:
            raise ValueError("A value is required; leave the field out to keep it.")
        return value


class Department(BaseModel):
    id: uuid.UUID
    name: str
    code: str | None
    created_at: datetime
    updated_at: datetime


class CreateDepartmentRequest(BaseModel):
    name: Name
    code: Code | None = None


class UpdateDepartmentRequest(_Update):
    required = ("name",)
    name: Name | None = None
    code: Code | None = None


class Designation(BaseModel):
    id: uuid.UUID
    title: str
    level: int | None
    created_at: datetime
    updated_at: datetime


class CreateDesignationRequest(BaseModel):
    title: Name
    level: Level | None = None


class UpdateDesignationRequest(_Update):
    required = ("title",)
    title: Name | None = None
    level: Level | None = None


class Location(BaseModel):
    id: uuid.UUID
    name: str
    city: str | None
    state_code: str
    country_code: str = Field(description="Always IN in the MVP")
    created_at: datetime
    updated_at: datetime


class CreateLocationRequest(BaseModel):
    name: Name
    city: Name | None = None
    state_code: StateCode


class UpdateLocationRequest(_Update):
    required = ("name", "state_code")
    name: Name | None = None
    city: Name | None = None
    state_code: StateCode | None = None
