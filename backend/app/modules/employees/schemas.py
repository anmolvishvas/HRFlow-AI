"""Request and response bodies for employees (API §5.2; DATABASE §5.3)."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

from app.core.email import EMAIL_PATTERN


class EmploymentType(StrEnum):
    """Matches the CHECK on `employees.employment_type`."""

    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    INTERN = "intern"


class EmployeeStatus(StrEnum):
    """Matches the CHECK on `employees.status` (FR-EMP-04)."""

    ONBOARDING = "onboarding"
    ACTIVE = "active"
    NOTICE = "notice"
    EXITED = "exited"


def _clean_text(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Enter a value.")
    return cleaned


_PHONE_SEPARATORS = re.compile(r"[\s\-()]")


def _strip_phone_separators(value: object) -> object:
    # "+91 98765-43210" is stored as "+919876543210" (E.164, DATABASE §5.3).
    return _PHONE_SEPARATORS.sub("", value) if isinstance(value, str) else value


# Whitespace is collapsed before the length check, so "  " is empty.
EmployeeCode = Annotated[str, AfterValidator(_clean_text), Field(min_length=1, max_length=30)]
PersonName = Annotated[str, AfterValidator(_clean_text), Field(min_length=1, max_length=100)]
Phone = Annotated[
    str,
    BeforeValidator(_strip_phone_separators),
    Field(pattern=r"^\+[1-9][0-9]{6,14}$", description="E.164, such as +919876543210"),
]


class CreateEmployeeRequest(BaseModel):
    """FR-EMP-03 identity and job fields. Restricted fields are set separately."""

    model_config = ConfigDict(extra="forbid")

    employee_code: EmployeeCode
    first_name: PersonName
    last_name: PersonName | None = None
    work_email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    phone: Phone | None = None
    department_id: uuid.UUID
    designation_id: uuid.UUID
    location_id: uuid.UUID
    manager_id: uuid.UUID | None = None
    employment_type: EmploymentType
    date_of_joining: date
    probation_end_date: date | None = None
    invite: bool = Field(
        default=False,
        description="Also create a login with the Employee role and email an invite",
    )


class Employee(BaseModel):
    """The HR view of an employee's identity and job fields (FR-EMP-03, FR-EMP-06)."""

    id: uuid.UUID
    employee_code: str
    first_name: str
    last_name: str | None
    work_email: str
    phone: str | None
    department_id: uuid.UUID
    designation_id: uuid.UUID
    location_id: uuid.UUID
    manager_id: uuid.UUID | None
    employment_type: EmploymentType
    status: EmployeeStatus
    date_of_joining: date
    probation_end_date: date | None
    exit_date: date | None
    exit_reason: str | None
    user_id: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime
