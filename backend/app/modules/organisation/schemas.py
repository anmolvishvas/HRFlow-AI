"""Request and response bodies for organisation settings (API §5.2; DATABASE §5.1)."""

from datetime import datetime
from enum import StrEnum
from functools import cache
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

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
