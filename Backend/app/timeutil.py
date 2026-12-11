from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

KARACHI = ZoneInfo("Asia/Karachi")
UTC = timezone.utc

ATTENDANCE_RULE = (
    "Attendance uses the company settings: shift start plus the grace period marks someone late, "
    "worked time under the half-day threshold becomes Half Day at checkout, weekly offs and holidays "
    "are skipped, and approved leave is excluded from the percentage unless the setting says it counts as present. "
    "A missing checkout stays visible. Today is not counted absent until that employee's cutoff has passed. "
    "A night-shift checkout closes the open check-in, so a Monday 9 PM check-in and a Tuesday 6 AM checkout belong to Monday."
)
TASK_RULE = "Tasks are counted in the month of their deadline."


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def karachi_today(now: datetime) -> date:
    return as_utc(now).astimezone(KARACHI).date()


def shift_bounds(settings: dict, shift: str) -> tuple[time, time]:
    if shift == "Morning":
        return settings["morning_start"], settings["morning_end"]
    if shift == "Evening":
        return settings["evening_start"], settings["evening_end"]
    return settings["night_start"], settings["night_end"]


def shift_date_for(now: datetime, shift: str, night_end: time) -> date:
    """Night check-ins before the scheduled end belong to the previous calendar day."""
    local = as_utc(now).astimezone(KARACHI)
    if shift == "Night" and local.time() < night_end:
        return local.date() - timedelta(days=1)
    return local.date()


def cutoff_at(shift_date: date, shift: str, settings: dict) -> datetime:
    start, _end = shift_bounds(settings, shift)
    return datetime.combine(shift_date, start, tzinfo=KARACHI) + timedelta(minutes=int(settings["grace_minutes"]))


def cutoff_passed(now: datetime, shift_date: date, shift: str, settings: dict) -> bool:
    return as_utc(now) >= cutoff_at(shift_date, shift, settings).astimezone(UTC)


def is_late(check_in: datetime, shift_date: date, shift: str, settings: dict) -> bool:
    return as_utc(check_in) > cutoff_at(shift_date, shift, settings).astimezone(UTC)


def month_bounds(month: date) -> tuple[date, date]:
    start = month.replace(day=1)
    if start.month == 12:
        next_month = date(start.year + 1, 1, 1)
    else:
        next_month = date(start.year, start.month + 1, 1)
    return start, next_month - timedelta(days=1)


def parse_month(value: str | None, today: date) -> date:
    from app.errors import AppError

    if not value:
        return today.replace(day=1)
    parts = value.split("-")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise AppError(422, "Choose a valid month.", {"month": "Use YYYY-MM."})
    year, month = int(parts[0]), int(parts[1])
    if month < 1 or month > 12:
        raise AppError(422, "Choose a valid month.", {"month": "Use YYYY-MM."})
    return date(year, month, 1)
