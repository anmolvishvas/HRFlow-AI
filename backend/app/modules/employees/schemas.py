"""Request and response bodies for employees (API §5.2; DATABASE §5.3)."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
)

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


class EmployeeSort(StrEnum):
    """Directory sort orders (API §2.6, API-25); `name` is the default."""

    NAME = "name"
    NAME_DESC = "-name"
    DATE_OF_JOINING = "date_of_joining"
    DATE_OF_JOINING_DESC = "-date_of_joining"


class Gender(StrEnum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say"


def _upper_compact(value: object) -> object:
    # "abcde 1234 f" -> "ABCDE1234F": identifiers are typed with spaces and in lower case.
    return "".join(value.split()).upper() if isinstance(value, str) else value


def _strip(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Enter a value.")
    return stripped


# Formats (API-23): PAN is 5 letters, 4 digits, 1 letter; UAN 12 digits; the ESI
# insurance number 10 digits; a bank account 9 to 18 digits; IFSC 4 letters, 0, then
# 6 letters or digits.
Compact = BeforeValidator(_upper_compact)
Pan = Annotated[
    str, Compact, Field(pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$", description="Such as ABCDE1234F")
]
Uan = Annotated[str, Compact, Field(pattern=r"^[0-9]{12}$", description="12 digits")]
EsiNumber = Annotated[str, Compact, Field(pattern=r"^[0-9]{10}$", description="10 digits")]
BankAccount = Annotated[str, Compact, Field(pattern=r"^[0-9]{9,18}$", description="9 to 18 digits")]
Ifsc = Annotated[
    str, Compact, Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$", description="Such as HDFC0001234")
]
Address = Annotated[str, AfterValidator(_strip), Field(min_length=1, max_length=500)]
EARLIEST_DATE_OF_BIRTH = date(1900, 1, 1)


class EmergencyContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PersonName
    relation: Annotated[str, AfterValidator(_clean_text), Field(min_length=1, max_length=50)]
    phone: Phone


class SensitiveField(StrEnum):
    """The Restricted fields of `employee_sensitive` (DATABASE §5.3), by API name."""

    DATE_OF_BIRTH = "date_of_birth"
    GENDER = "gender"
    PERSONAL_ADDRESS = "personal_address"
    EMERGENCY_CONTACT = "emergency_contact"
    PAN = "pan"
    UAN = "uan"
    ESI_NUMBER = "esi_number"
    BANK_ACCOUNT = "bank_account"
    BANK_IFSC = "bank_ifsc"


class EmployeeSensitiveValues(BaseModel):
    """Restricted fields (FR-EMP-03, NFR-SEC-05). Fields left out keep their value;
    `null` clears one. Values are encrypted before they are stored."""

    model_config = ConfigDict(extra="forbid")

    date_of_birth: date | None = None
    gender: Gender | None = None
    personal_address: Address | None = None
    emergency_contact: EmergencyContact | None = None
    pan: Pan | None = None
    uan: Uan | None = None
    esi_number: EsiNumber | None = None
    bank_account: BankAccount | None = None
    bank_ifsc: Ifsc | None = None

    @field_validator("date_of_birth")
    @classmethod
    def _plausible_birth_date(cls, value: date | None) -> date | None:
        if value is not None and value < EARLIEST_DATE_OF_BIRTH:
            raise ValueError("Enter a date of birth after 1900.")
        return value


class EmployeeSensitiveSummary(BaseModel):
    """What HR sees without revealing: the hints and which fields have a value."""

    pan_hint: str | None
    uan_hint: str | None
    esi_hint: str | None
    bank_account_hint: str | None
    recorded: list[SensitiveField]


class CreateEmployeeRequest(BaseModel):
    """FR-EMP-03 identity, job and, optionally, Restricted fields."""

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
    sensitive: EmployeeSensitiveValues | None = None
    invite: bool = Field(
        default=False,
        description="Also create a login with the Employee role and email an invite",
    )


class JobChangeReason(StrEnum):
    """`employee_job_history.change_reason` values HR may give; `joining` is set on create."""

    TRANSFER = "transfer"
    PROMOTION = "promotion"
    MANAGER_CHANGE = "manager_change"
    CORRECTION = "correction"


# Fields that may be left out of an update but not cleared with `null`.
REQUIRED_ON_UPDATE = (
    "first_name", "department_id", "designation_id", "location_id", "employment_type",
)  # fmt: skip


class UpdateEmployeeRequest(BaseModel):
    """Changes to personal and job fields (API §5.2, API-27, API-28). Fields left out
    keep their value. A job change needs `change_reason` and `effective_from`. The
    employee may send only `phone` and `emergency_contact` for their own record."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    first_name: PersonName | None = None
    last_name: PersonName | None = None
    phone: Phone | None = None
    probation_end_date: date | None = None
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    employment_type: EmploymentType | None = None
    emergency_contact: EmergencyContact | None = None
    change_reason: JobChangeReason | None = None
    effective_from: date | None = None

    @field_validator(*REQUIRED_ON_UPDATE, mode="before")
    @classmethod
    def _not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be empty.")
        return value


class StatusChangeRequest(BaseModel):
    """A lifecycle transition (FR-EMP-04, H1; API-29). `onboarding` is only set on create."""

    model_config = ConfigDict(extra="forbid")

    status: Literal[EmployeeStatus.ACTIVE, EmployeeStatus.NOTICE, EmployeeStatus.EXITED]
    exit_date: date | None = None
    exit_reason: (
        Annotated[str, AfterValidator(_strip), Field(min_length=1, max_length=500)] | None
    ) = None
    version: int = Field(ge=1)


class OrgChartNode(BaseModel):
    """One person in the org chart (FR-EMP-09; API-31). `manager_id` points at a node
    in the same chart, or is a root when it is null or outside the chart."""

    id: uuid.UUID
    name: str
    designation: str
    manager_id: uuid.UUID | None


class OrgChart(BaseModel):
    """The org chart as a flat list of nodes; `truncated` when it hit the size cap."""

    items: list[OrgChartNode]
    truncated: bool


class JobHistoryEntry(BaseModel):
    """One `employee_job_history` entry (FR-EMP-04; API-30)."""

    id: uuid.UUID
    effective_from: date
    department_id: uuid.UUID
    designation_id: uuid.UUID
    location_id: uuid.UUID
    manager_id: uuid.UUID | None
    employment_type: EmploymentType
    change_reason: Literal["joining", "transfer", "promotion", "manager_change", "correction"]
    recorded_by: uuid.UUID | None
    created_at: datetime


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


# --- Role-shaped profile views (FR-EMP-06; API §2, API-24) ---------------------------
# Fields a caller may not see are not in their view at all (API §2), so each view is
# its own schema. `view` tells the client which one it got.


class _DirectoryFields(BaseModel):
    """Non-sensitive fields every user of the organisation may see (FR-EMP-08)."""

    id: uuid.UUID
    employee_code: str
    first_name: str
    last_name: str | None
    work_email: str
    department_id: uuid.UUID
    designation_id: uuid.UUID
    location_id: uuid.UUID
    manager_id: uuid.UUID | None
    employment_type: EmploymentType
    status: EmployeeStatus


class _ProfileFields(_DirectoryFields):
    """Job and personal fields, without Restricted data (PRD §14)."""

    phone: str | None
    date_of_joining: date
    probation_end_date: date | None
    exit_date: date | None
    version: int


class EmployeeDirectoryView(_DirectoryFields):
    view: Literal["directory"] = "directory"


class EmployeeDirectoryItem(EmployeeDirectoryView):
    """A directory list row: the directory fields plus the manager's name, so a list
    can show it without looking each manager up (API-32)."""

    manager_name: str | None


class EmployeeProfileView(_ProfileFields):
    """For Org Admins, and managers within their reporting tree."""

    view: Literal["profile"] = "profile"


class EmployeeSelfView(_ProfileFields):
    """For the employee themselves, with their own Restricted field hints."""

    view: Literal["self"] = "self"
    sensitive: EmployeeSensitiveSummary


class EmployeeHRView(_ProfileFields):
    """For HR Managers: every field, with Restricted field hints."""

    view: Literal["hr"] = "hr"
    exit_reason: str | None
    user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    sensitive: EmployeeSensitiveSummary


EmployeeView = Annotated[
    EmployeeHRView | EmployeeSelfView | EmployeeProfileView | EmployeeDirectoryView,
    Field(discriminator="view"),
]


class RevealedValue(BaseModel):
    """One Restricted value in plain text (API §5.2 reveal, DESIGN §8.2)."""

    field: SensitiveField
    value: str | EmergencyContact
