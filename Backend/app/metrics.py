from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.query import load_settings
from app.timeutil import cutoff_passed, karachi_today, shift_date_for


def holiday_dates(conn, start: date, end: date) -> set[date]:
    rows = conn.execute(
        "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
        (start, end),
    ).fetchall()
    return {row["holiday_date"] for row in rows}


def attendance_between(conn, employee_ids: list[str], start: date, end: date) -> dict:
    if not employee_ids:
        return {}
    rows = conn.execute(
        """
        SELECT * FROM attendance
        WHERE employee_id = ANY(%s::uuid[]) AND shift_date BETWEEN %s AND %s
        """,
        (employee_ids, start, end),
    ).fetchall()
    return {(str(row["employee_id"]), row["shift_date"]): row for row in rows}


def approved_leaves(conn, employee_ids: list[str], start: date, end: date) -> list[dict]:
    if not employee_ids:
        return []
    return list(
        conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = ANY(%s::uuid[])
              AND status = 'Approved'
              AND start_date <= %s
              AND end_date >= %s
            """,
            (employee_ids, end, start),
        ).fetchall()
    )


def on_leave(leaves: list[dict], employee_id: str, day: date) -> bool:
    for leave in leaves:
        if str(leave["employee_id"]) == str(employee_id) and leave["start_date"] <= day <= leave["end_date"]:
            return True
    return False


def classify_day(day: date, employee: dict, settings: dict, holidays: set[date], row: dict | None, leave: bool, today: date, now: datetime) -> dict:
    """One classification used by the calendar, dashboard, and performance percentage."""
    if day < employee["joining_date"]:
        return _day(day, "Before joining", False, None, None, None)
    if day > today:
        if day.isoweekday() in set(settings["weekly_offs"]):
            return _day(day, "Weekly off", False, None, None, None)
        if day in holidays:
            return _day(day, "Holiday", False, None, None, None)
        return _day(day, "Upcoming", False, None, None, None)
    if day.isoweekday() in set(settings["weekly_offs"]):
        return _day(day, "Weekly off", False, None, None, None)
    if day in holidays:
        return _day(day, "Holiday", False, None, None, None)
    if row is not None:
        status = row["status"]
        open_shift = bool(row["check_in_at"] and not row["check_out_at"] and status != "Absent")
        if status == "Half Day":
            counts = (Decimal("0.5"), Decimal("1"))
        elif status == "Absent":
            counts = (Decimal("0"), Decimal("1"))
        elif status == "On Leave":
            counts = (Decimal("1"), Decimal("1")) if settings["leave_counts_as_present"] else None
        else:
            counts = (Decimal("1"), Decimal("1"))
        return _day(day, status, open_shift, row.get("check_in_at"), row.get("check_out_at"), counts)
    if leave:
        counts = (Decimal("1"), Decimal("1")) if settings["leave_counts_as_present"] else None
        return _day(day, "On Leave", False, None, None, counts)
    if day == today and not cutoff_passed(now, day, employee["shift"], settings):
        return _day(day, "Not due", False, None, None, None)
    return _day(day, "Absent", False, None, None, (Decimal("0"), Decimal("1")))


def totals_from_days(days: list[dict]) -> tuple[Decimal, Decimal]:
    attended = Decimal("0")
    denominator = Decimal("0")
    for day in days:
        counts = day["counts"]
        if counts is None:
            continue
        attended += counts[0]
        denominator += counts[1]
    return attended, denominator


def percentage_from_days(days: list[dict]) -> float | None:
    attended, denominator = totals_from_days(days)
    if denominator == 0:
        return None
    value = (attended / denominator * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return float(value)


def public_day(day: dict) -> dict:
    return {
        "date": day["date"],
        "status": day["status"],
        "open": day["open"],
        "check_in_at": day["check_in_at"],
        "check_out_at": day["check_out_at"],
    }


def month_days_for(conn, employee: dict, month: date, now: datetime) -> list[dict]:
    start = month.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(start.year, start.month + 1, 1) - timedelta(days=1)
    today = karachi_today(now)
    with conn.pipeline():
        settings_cur = conn.execute("SELECT * FROM company_settings WHERE id = 1")
        holiday_cur = conn.execute(
            "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
            (start, end),
        )
        attendance_cur = conn.execute(
            """
            SELECT * FROM attendance
            WHERE employee_id = %s AND shift_date BETWEEN %s AND %s
            """,
            (str(employee["id"]), start, end),
        )
        leave_cur = conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = %s AND status = 'Approved' AND start_date <= %s AND end_date >= %s
            """,
            (str(employee["id"]), end, start),
        )
    settings = settings_cur.fetchone()
    if settings is None:
        from app.errors import AppError

        raise AppError(500, "Attendance settings are missing.")
    from app.query import remember_settings

    remember_settings(settings)
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    rows = {(str(row["employee_id"]), row["shift_date"]): row for row in attendance_cur.fetchall()}
    leaves = list(leave_cur.fetchall())
    days = []
    cursor = start
    while cursor <= end:
        row = rows.get((str(employee["id"]), cursor))
        days.append(
            classify_day(
                cursor,
                employee,
                settings,
                holidays,
                row,
                on_leave(leaves, employee["id"], cursor),
                today,
                now,
            )
        )
        cursor += timedelta(days=1)
    return days


def percentages_from_loaded(employees, month, now, settings, holidays, attendance_rows, leaves) -> dict[str, float | None]:
    start = month.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(start.year, start.month + 1, 1) - timedelta(days=1)
    today = karachi_today(now)
    rows = {(str(row["employee_id"]), row["shift_date"]): row for row in attendance_rows}
    result = {}
    for employee in employees:
        days = []
        cursor = start
        while cursor <= end:
            row = rows.get((str(employee["id"]), cursor))
            days.append(
                classify_day(
                    cursor,
                    employee,
                    settings,
                    holidays,
                    row,
                    on_leave(leaves, employee["id"], cursor),
                    today,
                    now,
                )
            )
            cursor += timedelta(days=1)
        result[str(employee["id"])] = percentage_from_days(days)
    return result


def percentages_for(conn, employees: list[dict], month: date, now: datetime) -> dict[str, float | None]:
    if not employees:
        return {}
    start = month.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(start.year, start.month + 1, 1) - timedelta(days=1)
    ids = [str(employee["id"]) for employee in employees]
    with conn.pipeline():
        settings_cur = conn.execute("SELECT * FROM company_settings WHERE id = 1")
        holiday_cur = conn.execute(
            "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
            (start, end),
        )
        attendance_cur = conn.execute(
            """
            SELECT * FROM attendance
            WHERE employee_id = ANY(%s::uuid[]) AND shift_date BETWEEN %s AND %s
            """,
            (ids, start, end),
        )
        leave_cur = conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = ANY(%s::uuid[])
              AND status = 'Approved'
              AND start_date <= %s
              AND end_date >= %s
            """,
            (ids, end, start),
        )
    settings = settings_cur.fetchone()
    if settings is None:
        from app.errors import AppError

        raise AppError(500, "Attendance settings are missing.")
    from app.query import remember_settings

    remember_settings(settings)
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    return percentages_from_loaded(
        employees,
        month,
        now,
        settings,
        holidays,
        attendance_cur.fetchall(),
        list(leave_cur.fetchall()),
    )


def company_attendance(conn, month: date, now: datetime) -> dict:
    employees = list(conn.execute("SELECT id, joining_date, shift FROM employees WHERE status = 'Active'").fetchall())
    if not employees:
        return {"percentage": None, "attended": "0", "denominator": "0"}
    start = month.replace(day=1)
    end = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1) - timedelta(days=1)
    today = karachi_today(now)
    ids = [str(employee["id"]) for employee in employees]
    with conn.pipeline():
        settings_cur = conn.execute("SELECT * FROM company_settings WHERE id = 1")
        holiday_cur = conn.execute(
            "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
            (start, end),
        )
        attendance_cur = conn.execute(
            """
            SELECT * FROM attendance
            WHERE employee_id = ANY(%s::uuid[]) AND shift_date BETWEEN %s AND %s
            """,
            (ids, start, end),
        )
        leave_cur = conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = ANY(%s::uuid[])
              AND status = 'Approved' AND start_date <= %s AND end_date >= %s
            """,
            (ids, end, start),
        )
    settings = settings_cur.fetchone()
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    rows = {(str(row["employee_id"]), row["shift_date"]): row for row in attendance_cur.fetchall()}
    leaves = list(leave_cur.fetchall())
    attended = Decimal("0")
    denominator = Decimal("0")
    for employee in employees:
        days = []
        cursor = start
        while cursor <= end:
            days.append(
                classify_day(
                    cursor,
                    employee,
                    settings,
                    holidays,
                    rows.get((str(employee["id"]), cursor)),
                    on_leave(leaves, employee["id"], cursor),
                    today,
                    now,
                )
            )
            cursor += timedelta(days=1)
        part_attended, part_denominator = totals_from_days(days)
        attended += part_attended
        denominator += part_denominator
    percentage = None
    if denominator:
        percentage = float((attended / denominator * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return {"percentage": percentage, "attended": format(attended, "f"), "denominator": format(denominator, "f")}


def bucket_for(status: str) -> str:
    if status == "On Leave":
        return "leave"
    if status in {"Present", "Late", "Half Day"}:
        return "present"
    if status == "Absent":
        return "absent"
    if status == "Not due":
        return "not_due"
    return "off"


def _day(day, status, open_shift, check_in, check_out, counts):
    return {
        "date": day,
        "status": status,
        "open": open_shift,
        "check_in_at": check_in,
        "check_out_at": check_out,
        "counts": counts,
    }


def current_shift_date(now: datetime, employee: dict, settings: dict):
    return shift_date_for(now, employee["shift"], settings["night_end"])
