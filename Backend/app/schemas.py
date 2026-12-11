from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RecoveryIn(BaseModel):
    email: EmailStr


class PasswordChangeIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class TeamIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)


class EmployeeIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=20)
    role: Literal["CEO", "Manager", "User"]
    team_id: str | None = None
    joining_date: date
    shift: Literal["Morning", "Evening", "Night"]


class EmployeePatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    role: Literal["CEO", "Manager", "User"] | None = None
    team_id: str | None = None
    joining_date: date | None = None
    shift: Literal["Morning", "Evening", "Night"] | None = None
    status: Literal["Active", "Inactive"] | None = None


class SettingsIn(BaseModel):
    morning_start: str
    morning_end: str
    evening_start: str
    evening_end: str
    night_start: str
    night_end: str
    grace_minutes: int = Field(ge=0, le=120)
    half_day_hours: Decimal = Field(gt=0, le=12)
    weekly_offs: list[int]
    leave_counts_as_present: bool


class HolidayIn(BaseModel):
    holiday_date: date
    name: str = Field(min_length=2, max_length=80)


class CorrectionIn(BaseModel):
    employee_id: str
    shift_date: date
    status: Literal["Present", "Absent", "Late", "Half Day", "On Leave"]


class LeaveIn(BaseModel):
    leave_type: Literal["Annual", "Sick", "Unpaid", "Other"]
    start_date: date
    end_date: date
    reason: str = Field(min_length=3, max_length=500)


class DecisionIn(BaseModel):
    decision: Literal["Approved", "Rejected"]


class CandidateIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=7, max_length=20)
    email: EmailStr
    position: str = Field(min_length=2, max_length=80)
    team_id: str
    interview_at: datetime | None = None
    status: Literal["Scheduled", "Selected", "Rejected", "On Hold"] = "Scheduled"
    joining: Literal["Joined", "Not Joined"] = "Not Joined"
    remarks: str = Field(default="", max_length=2000)


class CandidatePatch(BaseModel):
    status: Literal["Scheduled", "Selected", "Rejected", "On Hold"] | None = None
    joining: Literal["Joined", "Not Joined"] | None = None
    remarks: str | None = Field(default=None, max_length=2000)
    interview_at: datetime | None = None


class TaskIn(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    assignee_id: str
    deadline: date
    priority: Literal["Low", "Medium", "High"]
    status: Literal["Pending", "In Progress", "Done"] = "Pending"


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=140)
    assignee_id: str | None = None
    deadline: date | None = None
    priority: Literal["Low", "Medium", "High"] | None = None
    status: Literal["Pending", "In Progress", "Done"] | None = None


class StatusIn(BaseModel):
    status: Literal["Pending", "In Progress", "Done"]


class ReviewIn(BaseModel):
    employee_id: str
    month: str
    rating: int = Field(ge=1, le=5)
    feedback: str = Field(default="", max_length=2000)
    version: int | None = Field(default=None, ge=1)


class SalaryIn(BaseModel):
    employee_id: str
    month: str
    base_salary: Decimal = Field(ge=0, le=100000000)
    bonus: Decimal = Field(default=0, ge=0, le=100000000)
    advance: Decimal = Field(default=0, ge=0, le=100000000)
    deduction: Decimal = Field(default=0, ge=0, le=100000000)


class SalaryUpdate(BaseModel):
    base_salary: Decimal = Field(ge=0, le=100000000)
    bonus: Decimal = Field(ge=0, le=100000000)
    advance: Decimal = Field(ge=0, le=100000000)
    deduction: Decimal = Field(ge=0, le=100000000)
    version: int = Field(ge=1)


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=3, max_length=2000)
    audience: Literal["Company", "Team"]
    team_id: str | None = None
    client_key: str | None = Field(default=None, max_length=80)


class AccessUpdate(BaseModel):
    action: str = Field(min_length=3, max_length=80)
    effect: Literal["allow", "deny", "inherit"]
    can_delegate: bool = False


class AccessGrantIn(BaseModel):
    action: str = Field(min_length=3, max_length=80)
    effect: Literal["allow", "deny", "inherit"]
    can_delegate: bool = False


class AccessBatchIn(BaseModel):
    role: Literal["CEO", "Manager", "User"] | None = None
    team_id: str | None = None
    clear_department: bool = False
    grants: list[AccessGrantIn] = []


class AssignEmailIn(BaseModel):
    email: EmailStr


class DelegateIn(BaseModel):
    employee_id: str
    action: str = Field(min_length=3, max_length=80)


class ManagerIn(BaseModel):
    employee_id: str
