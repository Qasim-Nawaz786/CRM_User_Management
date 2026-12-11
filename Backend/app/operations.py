import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from psycopg.errors import UniqueViolation

from app.audit import write_audit
from app.errors import AppError
from app.files import issue_url, store_new_file
from app.metrics import (
    approved_leaves,
    attendance_between,
    bucket_for,
    classify_day,
    current_shift_date,
    holiday_dates,
    month_days_for,
    on_leave,
    percentage_from_days,
    totals_from_days,
    percentages_for,
    percentages_from_loaded,
    public_day,
)
from app.people import salary_allowed, visible_employee
from app.permissions import (
    assert_candidate_visible,
    assert_salary_visible,
    can_assign_to,
    can_review_leave,
    require,
    same_person,
)
from app.query import (
    EMPLOYEE_COLUMNS,
    as_uuid,
    get_employee,
    like,
    load_settings,
    money,
    money_text,
    net_salary,
    page_window,
    paged,
    parse_clock,
)
from app.storage import get_storage
from app.timeutil import (
    ATTENDANCE_RULE,
    TASK_RULE,
    as_utc,
    is_late,
    karachi_today,
    month_bounds,
    parse_month,
    shift_date_for,
)

STATUSES = {"Present", "Absent", "Late", "Half Day", "On Leave"}
TASK_STATUSES = {"Pending", "In Progress", "Done"}


def check_in(conn, actor, now: datetime) -> dict:
    require(actor, "attendance.check")
    settings = load_settings(conn)
    shift_date = shift_date_for(now, actor["shift"], settings["night_end"])
    if shift_date < actor["joining_date"]:
        raise AppError(400, "This shift is before your joining date.")
    if _has_leave(conn, actor["id"], shift_date):
        raise AppError(400, "You are on approved leave for this shift.")
    _lock(conn, f"attendance:{actor['id']}")
    status = "Late" if is_late(now, shift_date, actor["shift"], settings) else "Present"
    inserted = conn.execute(
        """
        INSERT INTO attendance (id, employee_id, shift_date, shift, check_in_at, status)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT ON CONSTRAINT attendance_employee_shift_unique DO NOTHING
        RETURNING *
        """,
        (str(uuid.uuid4()), str(actor["id"]), shift_date, actor["shift"], as_utc(now), status),
    ).fetchone()
    if inserted:
        return {"already_checked_in": False, "message": "Checked in.", "record": _attendance_out(inserted)}
    updated = conn.execute(
        """
        UPDATE attendance
        SET check_in_at = %s, status = %s, shift = %s
        WHERE employee_id = %s AND shift_date = %s AND check_in_at IS NULL
        RETURNING *
        """,
        (as_utc(now), status, actor["shift"], str(actor["id"]), shift_date),
    ).fetchone()
    if updated:
        return {"already_checked_in": False, "message": "Checked in.", "record": _attendance_out(updated)}
    existing = conn.execute(
        "SELECT * FROM attendance WHERE employee_id = %s AND shift_date = %s",
        (str(actor["id"]), shift_date),
    ).fetchone()
    return {
        "already_checked_in": True,
        "message": "You are already checked in for this shift.",
        "record": _attendance_out(existing),
    }


def check_out(conn, actor, now: datetime) -> dict:
    require(actor, "attendance.check")
    settings = load_settings(conn)
    _lock(conn, f"attendance:{actor['id']}")
    shift_date = shift_date_for(now, actor["shift"], settings["night_end"])
    row = conn.execute(
        """
        SELECT * FROM attendance
        WHERE employee_id = %s AND shift_date = %s AND check_in_at IS NOT NULL AND check_out_at IS NULL
        FOR UPDATE
        """,
        (str(actor["id"]), shift_date),
    ).fetchone()
    if row is None:
        row = conn.execute(
            """
            SELECT * FROM attendance
            WHERE employee_id = %s AND check_in_at IS NOT NULL AND check_out_at IS NULL
            ORDER BY shift_date DESC
            LIMIT 1
            FOR UPDATE
            """,
            (str(actor["id"]),),
        ).fetchone()
    if row is None:
        closed = conn.execute(
            """
            SELECT 1 FROM attendance
            WHERE employee_id = %s AND check_out_at IS NOT NULL
            ORDER BY shift_date DESC
            LIMIT 1
            """,
            (str(actor["id"]),),
        ).fetchone()
        if closed:
            raise AppError(409, "This shift is already checked out.")
        raise AppError(400, "Check in before checking out.")
    if as_utc(now) <= as_utc(row["check_in_at"]):
        raise AppError(400, "Checkout time must be after check-in.")
    hours = Decimal(str((as_utc(now) - as_utc(row["check_in_at"])).total_seconds())) / Decimal("3600")
    status = "Half Day" if hours < Decimal(settings["half_day_hours"]) else row["status"]
    updated = conn.execute(
        """
        UPDATE attendance
        SET check_out_at = %s, status = %s
        WHERE id = %s AND check_out_at IS NULL
        RETURNING *
        """,
        (as_utc(now), status, str(row["id"])),
    ).fetchone()
    if updated is None:
        raise AppError(409, "This shift is already checked out.")
    return {"message": "Checked out.", "record": _attendance_out(updated)}


def correct_attendance(conn, actor, employee_id: str, shift_date: date, status: str) -> dict:
    if status not in STATUSES:
        raise AppError(422, "Choose a valid attendance status.", {"status": "Choose a valid status."})
    employee = get_employee(conn, as_uuid(employee_id, "employee_id"))
    if employee is None:
        raise AppError(404, "We could not find that employee.")
    require(actor, "attendance.correct", conn, employee.get("team_id"))
    if same_person(actor, employee["id"]):
        raise AppError(403, "You cannot correct your own attendance.")
    if actor["role"] != "CEO" and str(employee.get("team_id")) != str(actor.get("team_id")):
        raise AppError(403, "You can only correct attendance for your own department.")
    _lock(conn, f"attendance:{employee['id']}")
    existing = conn.execute(
        "SELECT * FROM attendance WHERE employee_id = %s AND shift_date = %s FOR UPDATE",
        (str(employee["id"]), shift_date),
    ).fetchone()
    if existing:
        row = conn.execute(
            """
            UPDATE attendance
            SET status = %s, corrected_by = %s, corrected_at = now()
            WHERE id = %s
            RETURNING *
            """,
            (status, str(actor["id"]), str(existing["id"])),
        ).fetchone()
    else:
        row = conn.execute(
            """
            INSERT INTO attendance (id, employee_id, shift_date, shift, status, corrected_by, corrected_at)
            VALUES (%s, %s, %s, %s, %s, %s, now())
            RETURNING *
            """,
            (str(uuid.uuid4()), str(employee["id"]), shift_date, employee["shift"], status, str(actor["id"])),
        ).fetchone()
    write_audit(conn, actor["id"], "attendance_correction", row["id"])
    return _attendance_out(row)


def calendar(conn, actor, employee_id: str, month: str | None, now: datetime) -> dict:
    from app.access import require_action

    if same_person(actor, employee_id):
        employee = actor
    else:
        employee = get_employee(conn, as_uuid(employee_id, "employee_id"))
        if employee is None:
            raise AppError(404, "We could not find that employee.")
        require_action(conn, actor, "attendance.view_department", employee.get("team_id"))
    selected = parse_month(month, karachi_today(now))
    days = month_days_for(conn, employee, selected, now)
    settings = load_settings(conn)
    return {
        "employee_id": employee["id"],
        "employee_name": employee["name"],
        "shift": employee["shift"],
        "shift_hours": _shift_hours(settings, employee["shift"]),
        "month": selected.strftime("%Y-%m"),
        "percentage": percentage_from_days(days),
        "rule": ATTENDANCE_RULE,
        "days": [public_day(day) for day in days],
    }


def my_today(conn, actor, now: datetime) -> dict:
    settings = load_settings(conn)
    shift_day = current_shift_date(now, actor, settings)
    with conn.pipeline():
        attendance_cur = conn.execute(
            "SELECT * FROM attendance WHERE employee_id = %s AND shift_date = %s",
            (str(actor["id"]), shift_day),
        )
        leave_cur = conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = %s AND status = 'Approved' AND start_date <= %s AND end_date >= %s
            """,
            (str(actor["id"]), shift_day, shift_day),
        )
        holiday_cur = conn.execute("SELECT holiday_date FROM holidays WHERE holiday_date = %s", (shift_day,))
    row = attendance_cur.fetchone()
    holidays = {item["holiday_date"] for item in holiday_cur.fetchall()}
    today = classify_day(
        shift_day,
        actor,
        settings,
        holidays,
        row,
        on_leave(list(leave_cur.fetchall()), actor["id"], shift_day),
        karachi_today(now),
        now,
    )
    status = today["status"]
    check_in = today["check_in_at"]
    check_out = today["check_out_at"]
    if status in {"On Leave", "Holiday", "Weekly off", "Before joining"}:
        action = "unavailable"
    elif check_in and not check_out:
        action = "check_out"
    elif check_in and check_out:
        action = "done"
    else:
        action = "check_in"
    return {
        "shift_date": shift_day,
        "shift": actor["shift"],
        "shift_hours": _shift_hours(settings, actor["shift"]),
        "status": status or "Not due",
        "check_in_at": check_in,
        "check_out_at": check_out,
        "open": bool(today["open"]),
        "action": action,
    }


def today_board(conn, actor, now: datetime, team_id: str | None = None) -> list[dict]:
    from app.access import scope_for

    if scope_for(conn, actor, "attendance.view_department") == "self" and not team_id:
        settings = load_settings(conn)
        people = [actor]
    else:
        where, args = _people_scope(conn, actor, team_id)
        with conn.pipeline():
            settings_cur = conn.execute("SELECT * FROM company_settings WHERE id = 1")
            people_cur = conn.execute(
            f"""
            SELECT {EMPLOYEE_COLUMNS}
            FROM employees e
            LEFT JOIN teams t ON t.id = e.team_id
            WHERE e.status = 'Active' AND {where}
            ORDER BY e.name
            """,
            args,
            )
        settings = settings_cur.fetchone()
        if settings is None:
            raise AppError(500, "Attendance settings are missing.")
        people = people_cur.fetchall()
    if not people:
        return []
    dates = [current_shift_date(now, person, settings) for person in people]
    ids = [str(person["id"]) for person in people]
    span_start, span_end = min(dates), max(dates)
    with conn.pipeline():
        attendance_cur = conn.execute(
            """
            SELECT * FROM attendance
            WHERE employee_id = ANY(%s::uuid[]) AND shift_date BETWEEN %s AND %s
            """,
            (ids, span_start, span_end),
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
            (ids, span_end, span_start),
        )
        holiday_cur = conn.execute(
            "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
            (span_start, span_end),
        )
    rows = {(str(row["employee_id"]), row["shift_date"]): row for row in attendance_cur.fetchall()}
    leaves = list(leave_cur.fetchall())
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    today = karachi_today(now)
    board = []
    for person, day in zip(people, dates):
        classified = classify_day(
            day,
            person,
            settings,
            holidays,
            rows.get((str(person["id"]), day)),
            on_leave(leaves, person["id"], day),
            today,
            now,
        )
        board.append(
            {
                "employee_id": person["id"],
                "name": person["name"],
                "team_id": person["team_id"],
                "team_name": person["team_name"],
                "shift": person["shift"],
                "shift_date": classified["date"],
                "status": classified["status"],
                "open": classified["open"],
                "bucket": bucket_for(classified["status"]),
                "check_in_at": classified["check_in_at"],
                "check_out_at": classified["check_out_at"],
            }
        )
    return board


def today_list(conn, actor, now, bucket, team_id, page, page_size):
    rows = today_board(conn, actor, now, team_id)
    if bucket:
        if bucket not in {"present", "absent", "leave", "not_due", "off"}:
            raise AppError(422, "Choose a valid attendance filter.", {"bucket": "Choose a valid filter."})
        rows = [row for row in rows if row["bucket"] == bucket]
    page, page_size, offset = page_window(page, page_size)
    return {"items": rows[offset : offset + page_size], "page": page, "page_size": page_size, "total": len(rows)}


def list_attendance_records(conn, actor, *, month, employee_id, status, page, page_size, now):
    page, page_size, offset = page_window(page, page_size)
    where, args = _attendance_filters(conn, actor, month, employee_id, status, now)
    count_sql = f"""
        SELECT count(*) AS n
        FROM attendance a
        JOIN employees e ON e.id = a.employee_id
        WHERE {where}
    """
    data_sql = f"""
        SELECT a.*, e.name AS employee_name, e.team_id, t.name AS team_name
        FROM attendance a
        JOIN employees e ON e.id = a.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE {where}
        ORDER BY a.shift_date DESC, e.name
        LIMIT %s OFFSET %s
    """
    result = paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)
    result["items"] = [_attendance_out(row) | {"employee_name": row["employee_name"], "team_name": row["team_name"]} for row in result["items"]]
    return result


def list_leaves(conn, actor, *, status, search, page, page_size):
    require(actor, "leave.create")
    page, page_size, offset = page_window(page, page_size)
    where, args = _leave_filters(actor, status, search, conn)
    count_sql = f"""
        SELECT count(*) AS n
        FROM leave_requests l
        JOIN employees e ON e.id = l.employee_id
        WHERE {where}
    """
    data_sql = f"""
        SELECT l.*, e.name AS employee_name, e.team_id, t.name AS team_name, d.name AS decided_by_name
        FROM leave_requests l
        JOIN employees e ON e.id = l.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        LEFT JOIN employees d ON d.id = l.decided_by
        WHERE {where}
        ORDER BY l.created_at DESC
        LIMIT %s OFFSET %s
    """
    return paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)


def create_leave(conn, actor, data) -> dict:
    require(actor, "leave.create")
    if data.end_date < data.start_date:
        raise AppError(422, "The end date must be on or after the start date.", {"end_date": "Choose an end date on or after the start date."})
    if (data.end_date - data.start_date).days > 30:
        raise AppError(422, "Leave can cover at most 31 days.", {"end_date": "Choose a shorter range."})
    overlap = conn.execute(
        """
        SELECT 1 FROM leave_requests
        WHERE employee_id = %s AND status IN ('Pending', 'Approved')
          AND start_date <= %s AND end_date >= %s
        """,
        (str(actor["id"]), data.end_date, data.start_date),
    ).fetchone()
    if overlap:
        raise AppError(409, "You already have leave covering these dates.")
    leave_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO leave_requests (id, employee_id, leave_type, start_date, end_date, reason, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'Pending')
        """,
        (leave_id, str(actor["id"]), data.leave_type, data.start_date, data.end_date, data.reason.strip()),
    )
    return _leave_by_id(conn, leave_id)


def decide_leave(conn, actor, leave_id: str, decision: str, now: datetime) -> dict:
    require(actor, "leave.review", conn)
    if decision not in {"Approved", "Rejected"}:
        raise AppError(422, "Choose approve or reject.", {"decision": "Choose approve or reject."})
    _lock(conn, f"leave:{leave_id}")
    row = conn.execute(
        """
        SELECT l.*, e.team_id, e.name AS employee_name
        FROM leave_requests l
        JOIN employees e ON e.id = l.employee_id
        WHERE l.id = %s
        FOR UPDATE OF l
        """,
        (as_uuid(leave_id),),
    ).fetchone()
    if row is None:
        raise AppError(404, "We could not find that leave request.")
    if same_person(actor, row["employee_id"]):
        raise AppError(403, "You cannot review your own leave.")
    if not can_review_leave(actor, {"id": row["employee_id"], "team_id": row["team_id"]}, conn):
        raise AppError(403, "You can only review leave for your own team.")
    updated = conn.execute(
        """
        UPDATE leave_requests
        SET status = %s, decided_by = %s, decided_at = %s
        WHERE id = %s AND status = 'Pending'
        RETURNING id
        """,
        (decision, str(actor["id"]), as_utc(now), str(row["id"])),
    ).fetchone()
    if updated is None:
        latest = conn.execute("SELECT status FROM leave_requests WHERE id = %s", (str(row["id"]),)).fetchone()
        raise AppError(
            409,
            "This request has already been processed.",
            extra={"status": latest["status"] if latest else row["status"]},
        )
    write_audit(conn, actor["id"], "leave_decision", row["id"])
    return _leave_by_id(conn, row["id"])


def list_candidates(conn, actor, *, search, status, team_id, page, page_size):
    from app.access import require_any

    require_any(conn, actor, ["interviews.view", "interviews.manage"])
    page, page_size, offset = page_window(page, page_size)
    where, args = _candidate_filters(actor, search, status, team_id)
    count_sql = f"SELECT count(*) AS n FROM candidates c WHERE {where}"
    data_sql = f"""
        SELECT c.*, t.name AS team_name
        FROM candidates c
        JOIN teams t ON t.id = c.team_id
        WHERE {where}
        ORDER BY c.created_at DESC
        LIMIT %s OFFSET %s
    """
    return paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)


def get_candidate(conn, actor, candidate_id: str):
    from app.access import explain, require_any

    require_any(conn, actor, ["interviews.view", "interviews.manage"])
    row = _candidate_row(conn, candidate_id)
    if actor["role"] != "CEO" and not (
        explain(conn, actor, "interviews.view", row.get("team_id"))["allowed"]
        or explain(conn, actor, "interviews.manage", row.get("team_id"))["allowed"]
    ):
        raise AppError(403, "You do not have access to this candidate.")
    if actor["role"] != "CEO" and str(row.get("team_id")) != str(actor.get("team_id")):
        raise AppError(403, "You do not have access to this candidate.")
    return row


def create_candidate(conn, actor, data) -> dict:
    require(actor, "candidates.manage", conn)
    team_id = as_uuid(data.team_id, "team_id")
    if actor["role"] == "Manager" and team_id != str(actor["team_id"]):
        raise AppError(403, "You can only add candidates for your own team.")
    if conn.execute("SELECT 1 FROM teams WHERE id = %s", (team_id,)).fetchone() is None:
        raise AppError(422, "Choose a valid team.", {"team_id": "Choose a valid team."})
    candidate_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO candidates
            (id, name, phone, email, position, team_id, interview_at, status, joining, remarks, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            candidate_id,
            data.name.strip(),
            data.phone.strip(),
            str(data.email).lower(),
            data.position.strip(),
            team_id,
            data.interview_at,
            data.status,
            data.joining,
            data.remarks.strip(),
            str(actor["id"]),
        ),
    )
    return _candidate_row(conn, candidate_id)


def update_candidate(conn, actor, candidate_id: str, changes: dict) -> dict:
    row = get_candidate(conn, actor, candidate_id)
    status = changes.get("status", row["status"])
    joining = changes.get("joining", row["joining"])
    remarks = changes.get("remarks", row["remarks"])
    interview_at = changes["interview_at"] if "interview_at" in changes else row["interview_at"]
    conn.execute(
        """
        UPDATE candidates
        SET status = %s, joining = %s, remarks = %s, interview_at = %s, updated_at = now()
        WHERE id = %s
        """,
        (status, joining, remarks.strip(), interview_at, str(row["id"])),
    )
    return _candidate_row(conn, row["id"])


def save_cv(conn, actor, candidate_id: str, data: bytes, original_name: str, created_keys: list) -> dict:
    row = get_candidate(conn, actor, candidate_id)
    storage = get_storage()
    file_id, key = store_new_file(
        conn,
        storage,
        kind="cv",
        owner_id=str(row["id"]),
        data=data,
        original_name=original_name,
        actor_id=str(actor["id"]),
    )
    created_keys.append(key)
    old_key = None
    old_id = row["cv_file_id"]
    if old_id:
        old = conn.execute("SELECT object_key FROM files WHERE id = %s", (str(old_id),)).fetchone()
        old_key = old["object_key"] if old else None
        conn.execute("UPDATE candidates SET cv_file_id = NULL WHERE id = %s", (str(row["id"]),))
        if old:
            conn.execute("DELETE FROM files WHERE id = %s", (str(old_id),))
    conn.execute(
        "UPDATE candidates SET cv_file_id = %s, updated_at = now() WHERE id = %s",
        (file_id, str(row["id"])),
    )
    return {"file_id": file_id, "old_key": old_key, "old_file_id": old_id}


def cv_url(conn, actor, candidate_id: str) -> dict:
    row = get_candidate(conn, actor, candidate_id)
    if not row["cv_file_id"]:
        raise AppError(404, "This candidate does not have a CV.")
    return issue_url(conn, actor, str(row["cv_file_id"]))


def list_tasks(conn, actor, *, search, status, priority, overdue, assignee_id, team_id, page, page_size, now):
    require(actor, "tasks.update_status")
    page, page_size, offset = page_window(page, page_size)
    today = karachi_today(now)
    where, args = _task_filters(actor, search, status, priority, overdue, assignee_id, team_id, today, conn)
    count_sql = f"""
        SELECT count(*) AS n
        FROM tasks t
        JOIN employees e ON e.id = t.assignee_id
        WHERE {where}
    """
    data_sql = f"""
        SELECT t.*, e.name AS assignee_name, teams.name AS team_name
        FROM tasks t
        JOIN employees e ON e.id = t.assignee_id
        JOIN teams ON teams.id = t.team_id
        WHERE {where}
        ORDER BY t.deadline, e.name
        LIMIT %s OFFSET %s
    """
    result = paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)
    result["items"] = [_task_out(row, today) for row in result["items"]]
    result["rule"] = TASK_RULE
    return result


def create_task(conn, actor, data, now: datetime) -> dict:
    require(actor, "tasks.create", conn)
    assignee = get_employee(conn, as_uuid(data.assignee_id, "assignee_id"))
    if assignee is None:
        raise AppError(422, "Choose an employee.", {"assignee_id": "Choose an employee."})
    if not can_assign_to(actor, assignee, conn) or assignee["team_id"] is None:
        raise AppError(403, "You can only assign tasks to your own team.")
    task_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO tasks (id, title, assignee_id, team_id, deadline, priority, status, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            task_id,
            data.title.strip(),
            str(assignee["id"]),
            str(assignee["team_id"]),
            data.deadline,
            data.priority,
            data.status,
            str(actor["id"]),
        ),
    )
    return _task_by_id(conn, task_id, karachi_today(now))


def update_task(conn, actor, task_id: str, changes: dict, now: datetime) -> dict:
    require(actor, "tasks.create", conn)
    task = _task_raw(conn, task_id)
    _assert_task_manager(actor, task)
    assignee_id = str(changes.get("assignee_id") or task["assignee_id"])
    assignee = get_employee(conn, as_uuid(assignee_id, "assignee_id"))
    if assignee is None or not can_assign_to(actor, assignee, conn) or assignee["team_id"] is None:
        raise AppError(403, "You can only assign tasks to your own team.")
    conn.execute(
        """
        UPDATE tasks
        SET title = %s, assignee_id = %s, team_id = %s, deadline = %s, priority = %s, status = %s, updated_at = now()
        WHERE id = %s
        """,
        (
            changes.get("title", task["title"]).strip(),
            str(assignee["id"]),
            str(assignee["team_id"]),
            changes.get("deadline", task["deadline"]),
            changes.get("priority", task["priority"]),
            changes.get("status", task["status"]),
            str(task["id"]),
        ),
    )
    return _task_by_id(conn, task["id"], karachi_today(now))


def update_task_status(conn, actor, task_id: str, status: str, now: datetime) -> dict:
    require(actor, "tasks.update_status")
    if status not in TASK_STATUSES:
        raise AppError(422, "Choose a valid status.", {"status": "Choose Pending, In Progress, or Done."})
    task = _task_raw(conn, task_id)
    if actor["role"] == "User" and not same_person(actor, task["assignee_id"]):
        raise AppError(403, "You can only update your own tasks.")
    if actor["role"] == "Manager" and str(task["team_id"]) != str(actor["team_id"]):
        raise AppError(403, "You can only update tasks for your own team.")
    conn.execute("UPDATE tasks SET status = %s, updated_at = now() WHERE id = %s", (status, str(task["id"])))
    return _task_by_id(conn, task["id"], karachi_today(now))


def _performance_facts(conn, people, ids, selected, start, end, now):
    if not people:
        return {}, {}, {}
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
        review_cur = conn.execute(
            "SELECT * FROM performance_reviews WHERE employee_id = ANY(%s::uuid[]) AND review_month = %s",
            (ids, selected),
        )
        task_cur = conn.execute(
            """
            SELECT assignee_id,
                   count(*) AS total,
                   count(*) FILTER (WHERE status = 'Done') AS completed
            FROM tasks
            WHERE assignee_id = ANY(%s::uuid[]) AND deadline BETWEEN %s AND %s
            GROUP BY assignee_id
            """,
            (ids, start, end),
        )
    settings = settings_cur.fetchone()
    if settings is None:
        raise AppError(500, "Attendance settings are missing.")
    from app.query import remember_settings

    remember_settings(settings)
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    percents = percentages_from_loaded(
        people,
        selected,
        now,
        settings,
        holidays,
        attendance_cur.fetchall(),
        list(leave_cur.fetchall()),
    )
    reviews = {str(row["employee_id"]): row for row in review_cur.fetchall()}
    tasks = {
        str(row["assignee_id"]): {"completed": row["completed"], "total": row["total"]}
        for row in task_cur.fetchall()
    }
    return percents, reviews, tasks


def list_performance(conn, actor, *, month, team_id, employee_id, page, page_size, now):
    require(actor, "performance.read")
    if employee_id:
        person = get_employee(conn, as_uuid(employee_id, "employee_id"))
        if person is None:
            raise AppError(404, "We could not find that employee.")
        from app.permissions import assert_employee_visible

        assert_employee_visible(actor, person, conn)
    selected = parse_month(month, karachi_today(now))
    start, end = month_bounds(selected)
    page, page_size, offset = page_window(page, page_size)
    where, args = _performance_scope(actor, team_id, employee_id, conn)
    page_result = paged(
        conn,
        f"SELECT count(*) AS n FROM employees e WHERE {where}",
        args,
        f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE {where}
        ORDER BY e.name
        LIMIT %s OFFSET %s
        """,
        [*args, page_size, offset],
        page,
        page_size,
    )
    total = page_result["total"]
    people = page_result["items"]
    ids = [str(person["id"]) for person in people]
    percents, reviews, tasks = _performance_facts(conn, people, ids, selected, start, end, now)
    items = []
    for person in people:
        review = reviews.get(str(person["id"]))
        counts = tasks.get(str(person["id"]), {"completed": 0, "total": 0})
        items.append(
            {
                "employee_id": person["id"],
                "employee_name": person["name"],
                "team_id": person["team_id"],
                "team_name": person["team_name"],
                "month": selected.strftime("%Y-%m"),
                "attendance_percentage": percents.get(str(person["id"])),
                "tasks_completed": counts["completed"],
                "tasks_total": counts["total"],
                "rating": None if review is None else review["rating"],
                "rating_label": "Not rated" if review is None or review["rating"] is None else str(review["rating"]),
                "feedback": "" if review is None else review["feedback"],
                "version": None if review is None else review["version"],
                "review_id": None if review is None else review["id"],
            }
        )
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "rule": TASK_RULE,
        "attendance_rule": ATTENDANCE_RULE,
    }


def save_performance(conn, actor, data, now: datetime) -> dict:
    employee = get_employee(conn, as_uuid(data.employee_id, "employee_id"))
    if employee is None:
        raise AppError(404, "We could not find that employee.")
    require(actor, "performance.rate", conn, employee.get("team_id"))
    if same_person(actor, employee["id"]):
        raise AppError(403, "You cannot rate your own performance.")
    if actor["role"] != "CEO" and str(employee.get("team_id")) != str(actor.get("team_id")):
        raise AppError(403, "You can only rate people in your own department.")
    selected = parse_month(data.month, karachi_today(now))
    _lock(conn, f"performance:{employee['id']}:{selected.isoformat()}")
    existing = conn.execute(
        "SELECT * FROM performance_reviews WHERE employee_id = %s AND review_month = %s FOR UPDATE",
        (str(employee["id"]), selected),
    ).fetchone()
    if existing is None:
        if data.version is not None:
            raise AppError(409, "This record was changed by someone else. Reload the latest version.")
        try:
            conn.execute(
                """
                INSERT INTO performance_reviews
                    (id, employee_id, review_month, rating, feedback, reviewed_by, version)
                VALUES (%s, %s, %s, %s, %s, %s, 1)
                """,
                (str(uuid.uuid4()), str(employee["id"]), selected, data.rating, data.feedback.strip(), str(actor["id"])),
            )
        except UniqueViolation:
            raise AppError(409, "This review was just saved by someone else. Reload the latest version.") from None
    else:
        if data.version is None:
            raise AppError(409, "This record was changed by someone else. Reload the latest version.")
        updated = conn.execute(
            """
            UPDATE performance_reviews
            SET rating = %s, feedback = %s, reviewed_by = %s, version = version + 1, updated_at = now()
            WHERE id = %s AND version = %s
            RETURNING id
            """,
            (data.rating, data.feedback.strip(), str(actor["id"]), str(existing["id"]), data.version),
        ).fetchone()
        if updated is None:
            latest = conn.execute("SELECT * FROM performance_reviews WHERE id = %s", (str(existing["id"]),)).fetchone()
            raise AppError(
                409,
                "This record was changed by someone else. Reload the latest version.",
                extra={"record": _review_conflict(latest)},
            )
    page = list_performance(conn, actor, month=selected.strftime("%Y-%m"), team_id=None, employee_id=str(employee["id"]), page=1, page_size=1, now=now)
    return page["items"][0]


def list_salary(conn, actor, *, month, employee_id, search, page, page_size, now):
    require(actor, "salary.read")
    page, page_size, offset = page_window(page, page_size)
    where, args = _salary_filters(actor, month, employee_id, search, now)
    count_sql = f"""
        SELECT count(*) AS n
        FROM salary_records s
        JOIN employees e ON e.id = s.employee_id
        WHERE {where}
    """
    data_sql = f"""
        SELECT s.*, e.name AS employee_name, t.name AS team_name
        FROM salary_records s
        JOIN employees e ON e.id = s.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE {where}
        ORDER BY s.payroll_month DESC, e.name
        LIMIT %s OFFSET %s
    """
    result = paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)
    result["items"] = [_salary_out(row) for row in result["items"]]
    result["currency"] = "PKR"
    return result


def create_salary(conn, actor, data) -> dict:
    require(actor, "salary.write")
    employee = get_employee(conn, as_uuid(data.employee_id, "employee_id"))
    if employee is None:
        raise AppError(422, "Choose an employee.", {"employee_id": "Choose an employee."})
    selected = parse_month(data.month, date.today())
    net = net_salary(money(data.base_salary), money(data.bonus), money(data.advance), money(data.deduction))
    salary_id = str(uuid.uuid4())
    try:
        conn.execute(
            """
            INSERT INTO salary_records
                (id, employee_id, payroll_month, base_salary, bonus, advance, deduction, net_salary, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                salary_id,
                str(employee["id"]),
                selected,
                money(data.base_salary),
                money(data.bonus),
                money(data.advance),
                money(data.deduction),
                net,
                str(actor["id"]),
            ),
        )
    except UniqueViolation:
        raise AppError(409, "A salary record already exists for that month. Reload it and edit that record.") from None
    write_audit(conn, actor["id"], "salary_edit", salary_id)
    return _salary_by_id(conn, salary_id)


def update_salary(conn, actor, salary_id: str, data) -> dict:
    require(actor, "salary.write")
    _lock(conn, f"salary:{salary_id}")
    current = conn.execute("SELECT * FROM salary_records WHERE id = %s FOR UPDATE", (as_uuid(salary_id),)).fetchone()
    if current is None:
        raise AppError(404, "We could not find that salary record.")
    net = net_salary(money(data.base_salary), money(data.bonus), money(data.advance), money(data.deduction))
    updated = conn.execute(
        """
        UPDATE salary_records
        SET base_salary = %s, bonus = %s, advance = %s, deduction = %s, net_salary = %s,
            version = version + 1, updated_by = %s, updated_at = now()
        WHERE id = %s AND version = %s
        RETURNING id
        """,
        (
            money(data.base_salary),
            money(data.bonus),
            money(data.advance),
            money(data.deduction),
            net,
            str(actor["id"]),
            str(current["id"]),
            data.version,
        ),
    ).fetchone()
    if updated is None:
        latest = conn.execute("SELECT * FROM salary_records WHERE id = %s", (str(current["id"]),)).fetchone()
        raise AppError(
            409,
            "This record was changed by someone else. Reload the latest version.",
            extra={"record": _salary_out(latest)},
        )
    write_audit(conn, actor["id"], "salary_edit", current["id"])
    return _salary_by_id(conn, current["id"])


def list_announcements(conn, actor, *, search, page, page_size):
    require(actor, "announcements.read")
    page, page_size, offset = page_window(page, page_size)
    where, args = _announcement_filters(actor, search, conn)
    count_sql = f"SELECT count(*) AS n FROM announcements a WHERE {where}"
    data_sql = f"""
        SELECT a.*, t.name AS team_name, e.name AS author_name
        FROM announcements a
        LEFT JOIN teams t ON t.id = a.team_id
        JOIN employees e ON e.id = a.created_by
        WHERE {where}
        ORDER BY a.created_at DESC
        LIMIT %s OFFSET %s
    """
    return paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)


def create_announcement(conn, actor, data) -> dict:
    client_key = (getattr(data, "client_key", None) or "").strip() or None
    if client_key:
        existing = conn.execute(
            "SELECT id FROM announcements WHERE created_by = %s AND client_key = %s",
            (str(actor["id"]), client_key),
        ).fetchone()
        if existing:
            return _announcement_by_id(conn, existing["id"])
    if data.audience == "Company":
        require(actor, "announcements.publish_company")
        team_id = None
    else:
        if not data.team_id and actor.get("team_id"):
            data.team_id = str(actor["team_id"])
        if not data.team_id:
            raise AppError(422, "Choose a department.", {"team_id": "Choose a department."})
        team_id = as_uuid(data.team_id, "team_id")
        require(actor, "announcements.publish_team", conn, team_id)
        if actor["role"] != "CEO" and team_id != str(actor.get("team_id")):
            raise AppError(403, "You can only publish to your own department.")
        if conn.execute("SELECT 1 FROM teams WHERE id = %s", (team_id,)).fetchone() is None:
            raise AppError(422, "Choose a valid department.", {"team_id": "Choose a department."})
    announcement_id = str(uuid.uuid4())
    try:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO announcements (id, title, body, audience, team_id, created_by, client_key)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (announcement_id, data.title.strip(), data.body.strip(), data.audience, team_id, str(actor["id"]), client_key),
            )
    except UniqueViolation:
        existing = conn.execute(
            "SELECT id FROM announcements WHERE created_by = %s AND client_key = %s",
            (str(actor["id"]), client_key),
        ).fetchone()
        return _announcement_by_id(conn, existing["id"])
    return _announcement_by_id(conn, announcement_id)


def audience_preview(conn, actor, audience: str, team_id: str | None) -> dict:
    if audience == "Company":
        require(actor, "announcements.publish_company")
        row = conn.execute("SELECT count(*) AS n FROM employees WHERE status = 'Active'").fetchone()
        return {"audience": "Company", "label": f"Whole company · {row['n']} members", "count": row["n"], "team_id": None}
    if not team_id and actor.get("team_id"):
        team_id = str(actor["team_id"])
    if not team_id:
        raise AppError(422, "Choose a department.", {"team_id": "Choose a department."})
    team_id = as_uuid(team_id, "team_id")
    require(actor, "announcements.publish_team", conn, team_id)
    if actor["role"] != "CEO" and team_id != str(actor.get("team_id")):
        raise AppError(403, "You can only publish to your own department.")
    team = conn.execute("SELECT id, name FROM teams WHERE id = %s", (team_id,)).fetchone()
    if team is None:
        raise AppError(422, "Choose a valid department.", {"team_id": "Choose a department."})
    row = conn.execute(
        "SELECT count(*) AS n FROM employees WHERE team_id = %s AND status = 'Active'",
        (team_id,),
    ).fetchone()
    return {
        "audience": "Team",
        "label": f"{team['name']} · {row['n']} members",
        "count": row["n"],
        "team_id": team["id"],
        "department_name": team["name"],
    }


def settings_view(conn, _actor) -> dict:
    row = load_settings(conn)
    return {
        "morning_start": _hhmm(row["morning_start"]),
        "morning_end": _hhmm(row["morning_end"]),
        "evening_start": _hhmm(row["evening_start"]),
        "evening_end": _hhmm(row["evening_end"]),
        "night_start": _hhmm(row["night_start"]),
        "night_end": _hhmm(row["night_end"]),
        "grace_minutes": row["grace_minutes"],
        "half_day_hours": money_text(row["half_day_hours"]),
        "weekly_offs": list(row["weekly_offs"]),
        "leave_counts_as_present": row["leave_counts_as_present"],
        "timezone": row["timezone"],
        "rule": ATTENDANCE_RULE,
    }


def update_settings(conn, actor, data) -> dict:
    require(actor, "settings.update")
    from app.query import clear_settings_cache

    offs = sorted(set(data.weekly_offs))
    if not offs or any(day < 1 or day > 7 for day in offs) or len(offs) == 7:
        raise AppError(422, "Choose at least one working day.", {"weekly_offs": "Leave at least one working day."})
    conn.execute(
        """
        UPDATE company_settings
        SET morning_start = %s, morning_end = %s, evening_start = %s, evening_end = %s,
            night_start = %s, night_end = %s, grace_minutes = %s, half_day_hours = %s,
            weekly_offs = %s, leave_counts_as_present = %s, updated_at = now()
        WHERE id = 1
        """,
        (
            parse_clock(data.morning_start, "morning_start"),
            parse_clock(data.morning_end, "morning_end"),
            parse_clock(data.evening_start, "evening_start"),
            parse_clock(data.evening_end, "evening_end"),
            parse_clock(data.night_start, "night_start"),
            parse_clock(data.night_end, "night_end"),
            data.grace_minutes,
            money(data.half_day_hours),
            offs,
            data.leave_counts_as_present,
        ),
    )
    clear_settings_cache()
    return settings_view(conn, actor)


def list_holidays(conn) -> dict:
    rows = conn.execute("SELECT id, holiday_date, name FROM holidays ORDER BY holiday_date").fetchall()
    return {"items": list(rows)}


def add_holiday(conn, actor, data) -> dict:
    require(actor, "settings.update")
    holiday_id = str(uuid.uuid4())
    try:
        conn.execute(
            "INSERT INTO holidays (id, holiday_date, name) VALUES (%s, %s, %s)",
            (holiday_id, data.holiday_date, data.name.strip()),
        )
    except UniqueViolation:
        raise AppError(409, "That date is already a holiday.") from None
    return conn.execute("SELECT id, holiday_date, name FROM holidays WHERE id = %s", (holiday_id,)).fetchone()


def delete_holiday(conn, actor, holiday_id: str) -> dict:
    require(actor, "settings.update")
    deleted = conn.execute("DELETE FROM holidays WHERE id = %s RETURNING id", (as_uuid(holiday_id),)).fetchone()
    if deleted is None:
        raise AppError(404, "We could not find that holiday.")
    return {"deleted": True}


def dashboard(conn, actor, now: datetime) -> dict:
    require(actor, "dashboard.read")
    board = today_board(conn, actor, now, None)
    cards = []
    if actor["role"] == "CEO":
        active_where, active_args = _people_scope(conn, actor, None)
        active_args.append("Active")
        candidate_where, candidate_args = _candidate_filters(actor, None, "Scheduled", None)
        task_where, task_args = _task_filters(actor, None, "unfinished", None, False, None, None, karachi_today(now), conn)
        leave_where, leave_args = _leave_filters(actor, "Pending", None, conn)
        with conn.pipeline():
            active_cur = conn.execute(
                f"SELECT count(*) AS n FROM employees e WHERE {active_where} AND e.status = %s",
                active_args,
            )
            candidate_cur = conn.execute(
                f"SELECT count(*) AS n FROM candidates c WHERE {candidate_where}",
                candidate_args,
            )
            task_cur = conn.execute(
                f"SELECT count(*) AS n FROM tasks t JOIN employees e ON e.id = t.assignee_id WHERE {task_where}",
                task_args,
            )
            leave_cur = conn.execute(
                f"SELECT count(*) AS n FROM leave_requests l JOIN employees e ON e.id = l.employee_id WHERE {leave_where}",
                leave_args,
            )
        cards = [
            _card("active_employees", "Active employees", active_cur.fetchone()["n"], "/users?status=Active"),
            _card("present_today", "Present today", _bucket_count(board, "present"), "/attendance?bucket=present"),
            _card("absent_today", "Absent today", _bucket_count(board, "absent"), "/attendance?bucket=absent"),
            _card("on_leave_today", "On leave today", _bucket_count(board, "leave"), "/attendance?bucket=leave"),
            _card("pending_interviews", "Pending interviews", candidate_cur.fetchone()["n"], "/interviews?status=Scheduled"),
            _card("unfinished_tasks", "Unfinished tasks", task_cur.fetchone()["n"], "/tasks?status=unfinished"),
            _card("pending_leaves", "Pending leave", leave_cur.fetchone()["n"], "/leaves?status=Pending"),
        ]
    elif actor["role"] == "Manager":
        cards = [
            _card("present_today", "Present today", _bucket_count(board, "present"), "/attendance?bucket=present"),
            _card("absent_today", "Absent today", _bucket_count(board, "absent"), "/attendance?bucket=absent"),
            _card("on_leave_today", "On leave today", _bucket_count(board, "leave"), "/attendance?bucket=leave"),
            _card("unfinished_tasks", "Unfinished tasks", _count_tasks(conn, actor, now), "/tasks?status=unfinished"),
            _card("pending_leaves", "Pending leave", _count_leaves(conn, actor, "Pending"), "/leaves?status=Pending"),
        ]
    me = next((row for row in board if str(row["employee_id"]) == str(actor["id"])), None)
    today = karachi_today(now)
    selected = today.replace(day=1)
    start, end = month_bounds(selected)
    settings = load_settings(conn)
    ann_where, ann_args = _announcement_filters(actor, None, conn)
    task_where, task_args = _task_filters(actor, None, "unfinished", None, False, str(actor["id"]), None, today)
    with conn.pipeline():
        ann_cur = conn.execute(
            f"""
            SELECT a.*, t.name AS team_name, e.name AS author_name
            FROM announcements a
            LEFT JOIN teams t ON t.id = a.team_id
            JOIN employees e ON e.id = a.created_by
            WHERE {ann_where}
            ORDER BY a.created_at DESC
            LIMIT 5
            """,
            ann_args,
        )
        task_cur = conn.execute(
            f"""
            SELECT t.*, e.name AS assignee_name, teams.name AS team_name
            FROM tasks t
            JOIN employees e ON e.id = t.assignee_id
            JOIN teams ON teams.id = t.team_id
            WHERE {task_where}
            ORDER BY t.deadline, e.name
            LIMIT 8
            """,
            task_args,
        )
        review_cur = conn.execute(
            "SELECT * FROM performance_reviews WHERE employee_id = %s AND review_month = %s",
            (str(actor["id"]), selected),
        )
        counts_cur = conn.execute(
            """
            SELECT count(*) AS total, count(*) FILTER (WHERE status = 'Done') AS completed
            FROM tasks
            WHERE assignee_id = %s AND deadline BETWEEN %s AND %s
            """,
            (str(actor["id"]), start, end),
        )
        month_attendance_cur = conn.execute(
            "SELECT * FROM attendance WHERE employee_id = %s AND shift_date BETWEEN %s AND %s",
            (str(actor["id"]), start, end),
        )
        month_leave_cur = conn.execute(
            """
            SELECT employee_id, start_date, end_date
            FROM leave_requests
            WHERE employee_id = %s AND status = 'Approved' AND start_date <= %s AND end_date >= %s
            """,
            (str(actor["id"]), end, start),
        )
        holiday_cur = conn.execute(
            "SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",
            (start, end),
        )
        if actor["role"] == "CEO":
            overdue_cur = conn.execute(
                "SELECT count(*) AS n FROM tasks WHERE status <> 'Done' AND deadline < %s",
                (today,),
            )
            interviews_today_cur = conn.execute(
                """
                SELECT count(*) AS n FROM candidates
                WHERE status = 'Scheduled'
                  AND (interview_at AT TIME ZONE 'Asia/Karachi')::date = %s
                """,
                (today,),
            )
            interviews_month_cur = conn.execute(
                """
                SELECT count(*) AS n FROM candidates
                WHERE interview_at IS NOT NULL
                  AND (interview_at AT TIME ZONE 'Asia/Karachi')::date BETWEEN %s AND %s
                """,
                (start, end),
            )
            month_tasks_cur = conn.execute(
                """
                SELECT count(*) FILTER (WHERE status = 'Done') AS completed, count(*) AS total
                FROM tasks WHERE deadline BETWEEN %s AND %s
                """,
                (start, end),
            )
            department_cur = conn.execute(
                """
                SELECT t.id, t.name, m.name AS manager_name,
                       (SELECT count(*) FROM employees e WHERE e.team_id = t.id AND e.status = 'Active') AS active_members,
                       (SELECT count(*) FROM tasks k WHERE k.team_id = t.id AND k.status <> 'Done' AND k.deadline < %s) AS overdue_tasks
                FROM teams t
                LEFT JOIN employees m ON m.id = t.manager_id
                ORDER BY t.name
                """,
                (today,),
            )
            unassigned_cur = conn.execute(
                "SELECT count(*) AS n FROM employees WHERE status = 'Active' AND team_id IS NULL"
            )
            active_cur = conn.execute("SELECT id, joining_date, shift FROM employees WHERE status = 'Active'")
            company_attendance_cur = conn.execute(
                """
                SELECT a.* FROM attendance a
                JOIN employees e ON e.id = a.employee_id AND e.status = 'Active'
                WHERE a.shift_date BETWEEN %s AND %s
                """,
                (start, end),
            )
            company_leave_cur = conn.execute(
                """
                SELECT l.employee_id, l.start_date, l.end_date
                FROM leave_requests l
                JOIN employees e ON e.id = l.employee_id AND e.status = 'Active'
                WHERE l.status = 'Approved' AND l.start_date <= %s AND l.end_date >= %s
                """,
                (end, start),
            )
    review = review_cur.fetchone()
    counts = counts_cur.fetchone()
    month_rows = {(str(actor["id"]), row["shift_date"]): row for row in month_attendance_cur.fetchall()}
    month_leaves = list(month_leave_cur.fetchall())
    holidays = {row["holiday_date"] for row in holiday_cur.fetchall()}
    days = []
    cursor = start
    while cursor <= end:
        days.append(
            classify_day(
                cursor,
                actor,
                settings,
                holidays,
                month_rows.get((str(actor["id"]), cursor)),
                on_leave(month_leaves, actor["id"], cursor),
                today,
                now,
            )
        )
        cursor += timedelta(days=1)
    company_snapshot = None
    departments = []
    company_month = None
    if actor["role"] == "CEO":
        pending_leave = next((card["count"] for card in cards if card["key"] == "pending_leaves"), 0)
        overdue = overdue_cur.fetchone()["n"]
        interviews_today = interviews_today_cur.fetchone()["n"]
        company_snapshot = {
            "text": attention_sentence(overdue, pending_leave, interviews_today),
            "overdue_tasks": overdue,
            "pending_leave": pending_leave,
            "interviews_today": interviews_today,
        }
        present = {}
        leaving = {}
        for row in board:
            key = None if row["team_id"] is None else str(row["team_id"])
            if row["bucket"] == "present":
                present[key] = present.get(key, 0) + 1
            elif row["bucket"] == "leave":
                leaving[key] = leaving.get(key, 0) + 1
        departments = {
            "items": [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "manager_name": row["manager_name"],
                    "active_members": row["active_members"],
                    "present_today": present.get(str(row["id"]), 0),
                    "on_leave_today": leaving.get(str(row["id"]), 0),
                    "overdue_tasks": row["overdue_tasks"],
                }
                for row in department_cur.fetchall()
            ],
            "unassigned": {
                "active_members": unassigned_cur.fetchone()["n"],
                "present_today": present.get(None, 0),
                "on_leave_today": leaving.get(None, 0),
                "overdue_tasks": 0,
            },
        }
        company_rows = {(str(row["employee_id"]), row["shift_date"]): row for row in company_attendance_cur.fetchall()}
        company_leaves = list(company_leave_cur.fetchall())
        attended = Decimal("0")
        denominator = Decimal("0")
        for person in active_cur.fetchall():
            person_days = []
            day_cursor = start
            while day_cursor <= end:
                person_days.append(
                    classify_day(
                        day_cursor,
                        person,
                        settings,
                        holidays,
                        company_rows.get((str(person["id"]), day_cursor)),
                        on_leave(company_leaves, person["id"], day_cursor),
                        today,
                        now,
                    )
                )
                day_cursor += timedelta(days=1)
            part_attended, part_denominator = totals_from_days(person_days)
            attended += part_attended
            denominator += part_denominator
        percentage = None
        if denominator:
            percentage = float((attended / denominator * Decimal("100")).quantize(Decimal("0.1")))
        month_tasks = month_tasks_cur.fetchone()
        company_month = {
            "label": selected.strftime("%B %Y"),
            "tasks_completed": month_tasks["completed"],
            "tasks_total": month_tasks["total"],
            "interviews_scheduled": interviews_month_cur.fetchone()["n"],
            "interviews_label": "Interviews scheduled this month",
            "attendance_percentage": percentage,
            "attendance_attended": format(attended, "f"),
            "attendance_denominator": format(denominator, "f"),
        }
    return {
        "role": actor["role"],
        "cards": cards,
        "announcements": list(ann_cur.fetchall()),
        "my_attendance": me,
        "my_tasks": [_task_out(row, today) for row in task_cur.fetchall()],
        "my_performance": {
            "employee_id": actor["id"],
            "employee_name": actor["name"],
            "team_id": actor["team_id"],
            "team_name": actor["team_name"],
            "month": selected.strftime("%Y-%m"),
            "attendance_percentage": percentage_from_days(days),
            "tasks_completed": counts["completed"],
            "tasks_total": counts["total"],
            "rating": None if review is None else review["rating"],
            "rating_label": "Not rated" if review is None or review["rating"] is None else str(review["rating"]),
            "feedback": "" if review is None else review["feedback"],
            "version": None if review is None else review["version"],
            "review_id": None if review is None else review["id"],
        },
        "task_rule": TASK_RULE,
        "attendance_rule": ATTENDANCE_RULE,
        "company_snapshot": company_snapshot,
        "departments": departments,
        "company_month": company_month,
    }


def attention_sentence(overdue: int, pending_leave: int, interviews_today: int) -> str:
    parts = []
    if overdue:
        parts.append(f"{overdue} overdue {'task' if overdue == 1 else 'tasks'}.")
    if pending_leave:
        parts.append(
            f"{pending_leave} leave {'request is' if pending_leave == 1 else 'requests are'} waiting for a decision."
        )
    if interviews_today:
        parts.append(
            f"{interviews_today} {'interview is' if interviews_today == 1 else 'interviews are'} scheduled today."
        )
    if not parts:
        return "Nothing needs your attention right now."
    return " ".join(parts)


def _company_snapshot(conn, board, now, cards) -> dict:
    today = karachi_today(now)
    with conn.pipeline():
        overdue_cur = conn.execute(
            "SELECT count(*) AS n FROM tasks WHERE status <> 'Done' AND deadline < %s",
            (today,),
        )
        interview_cur = conn.execute(
            """
            SELECT count(*) AS n FROM candidates
            WHERE status = 'Scheduled'
              AND (interview_at AT TIME ZONE 'Asia/Karachi')::date = %s
            """,
            (today,),
        )
    overdue = overdue_cur.fetchone()["n"]
    interviews_today = interview_cur.fetchone()["n"]
    pending_leave = next((card["count"] for card in cards if card["key"] == "pending_leaves"), 0)
    return {
        "text": attention_sentence(overdue, pending_leave, interviews_today),
        "overdue_tasks": overdue,
        "pending_leave": pending_leave,
        "interviews_today": interviews_today,
    }


def _department_overview(conn, board, today: date) -> dict:
    rows = conn.execute(
        """
        SELECT t.id, t.name, m.name AS manager_name,
               (SELECT count(*) FROM employees e WHERE e.team_id = t.id AND e.status = 'Active') AS active_members,
               (SELECT count(*) FROM tasks k WHERE k.team_id = t.id AND k.status <> 'Done' AND k.deadline < %s) AS overdue_tasks
        FROM teams t
        LEFT JOIN employees m ON m.id = t.manager_id
        ORDER BY t.name
        """,
        (today,),
    ).fetchall()
    present = {}
    on_leave = {}
    for row in board:
        key = None if row["team_id"] is None else str(row["team_id"])
        if row["bucket"] == "present":
            present[key] = present.get(key, 0) + 1
        elif row["bucket"] == "leave":
            on_leave[key] = on_leave.get(key, 0) + 1
    departments = [
        {
            "id": row["id"],
            "name": row["name"],
            "manager_name": row["manager_name"],
            "active_members": row["active_members"],
            "present_today": present.get(str(row["id"]), 0),
            "on_leave_today": on_leave.get(str(row["id"]), 0),
            "overdue_tasks": row["overdue_tasks"],
        }
        for row in rows
    ]
    unassigned = conn.execute(
        "SELECT count(*) AS n FROM employees WHERE status = 'Active' AND team_id IS NULL"
    ).fetchone()["n"]
    return {
        "items": departments,
        "unassigned": {
            "active_members": unassigned,
            "present_today": present.get(None, 0),
            "on_leave_today": on_leave.get(None, 0),
            "overdue_tasks": 0,
        },
    }


def _company_month(conn, now, selected: date, start: date, end: date) -> dict:
    from app.metrics import company_attendance

    with conn.pipeline():
        task_cur = conn.execute(
            """
            SELECT count(*) FILTER (WHERE status = 'Done') AS completed, count(*) AS total
            FROM tasks
            WHERE deadline BETWEEN %s AND %s
            """,
            (start, end),
        )
        interview_cur = conn.execute(
            """
            SELECT count(*) AS n FROM candidates
            WHERE interview_at IS NOT NULL
              AND (interview_at AT TIME ZONE 'Asia/Karachi')::date BETWEEN %s AND %s
            """,
            (start, end),
        )
    tasks = task_cur.fetchone()
    attendance = company_attendance(conn, selected, now)
    return {
        "label": selected.strftime("%B %Y"),
        "tasks_completed": tasks["completed"],
        "tasks_total": tasks["total"],
        "interviews_scheduled": interview_cur.fetchone()["n"],
        "interviews_label": "Interviews scheduled this month",
        "attendance_percentage": attendance["percentage"],
        "attendance_attended": attendance["attended"],
        "attendance_denominator": attendance["denominator"],
    }


def employee_summary(conn, actor, employee_id: str, month: str | None, now: datetime) -> dict:
    employee = visible_employee(conn, actor, employee_id)
    selected = parse_month(month, karachi_today(now))
    days = month_days_for(conn, employee, selected, now)
    start, end = month_bounds(selected)
    counts = _task_counts(conn, [str(employee["id"])], start, end).get(str(employee["id"]), {"completed": 0, "total": 0})
    review = _reviews(conn, [str(employee["id"])], selected).get(str(employee["id"]))
    payload = {
        "employee_id": employee["id"],
        "month": selected.strftime("%Y-%m"),
        "attendance_percentage": percentage_from_days(days),
        "attendance_rule": ATTENDANCE_RULE,
        "leave_days": sum(1 for day in days if day["status"] == "On Leave"),
        "tasks_completed": counts["completed"],
        "tasks_total": counts["total"],
        "task_rule": TASK_RULE,
        "performance": {
            "rating_label": "Not rated" if review is None or review["rating"] is None else str(review["rating"]),
            "feedback": "" if review is None else review["feedback"],
            "version": None if review is None else review["version"],
        },
    }
    if salary_allowed(actor, employee["id"]):
        salary = conn.execute(
            "SELECT * FROM salary_records WHERE employee_id = %s AND payroll_month = %s",
            (str(employee["id"]), selected),
        ).fetchone()
        payload["salary"] = None if salary is None else _salary_out(salary)
    return payload


def list_employee_total(conn, actor, status: str) -> int:
    where, args = _people_scope(conn, actor, None)
    if status:
        where += " AND e.status = %s"
        args.append(status)
    return conn.execute(f"SELECT count(*) AS n FROM employees e WHERE {where}", args).fetchone()["n"]


def _count_candidates(conn, actor, status: str) -> int:
    where, args = _candidate_filters(actor, None, status, None)
    return conn.execute(f"SELECT count(*) AS n FROM candidates c WHERE {where}", args).fetchone()["n"]


def _count_tasks(conn, actor, now) -> int:
    where, args = _task_filters(actor, None, "unfinished", None, False, None, None, karachi_today(now), conn)
    return conn.execute(
        f"SELECT count(*) AS n FROM tasks t JOIN employees e ON e.id = t.assignee_id WHERE {where}",
        args,
    ).fetchone()["n"]


def _count_leaves(conn, actor, status: str) -> int:
    where, args = _leave_filters(actor, status, None, conn)
    return conn.execute(
        f"SELECT count(*) AS n FROM leave_requests l JOIN employees e ON e.id = l.employee_id WHERE {where}",
        args,
    ).fetchone()["n"]


def _people_scope(conn, actor, team_id, action: str = "attendance.view_department"):
    from app.access import scope_for

    where = ["TRUE"]
    args: list = []
    scope = scope_for(conn, actor, action)
    if scope == "department":
        where.append("e.team_id = %s")
        args.append(str(actor["team_id"]))
        if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
            raise AppError(403, "You can only view your own department.")
    elif scope == "self":
        where.append("e.id = %s")
        args.append(str(actor["id"]))
        if team_id:
            raise AppError(403, "You can only view your own attendance.")
    elif team_id:
        where.append("e.team_id = %s")
        args.append(as_uuid(team_id, "team_id"))
    return " AND ".join(where), args


def _attendance_filters(conn, actor, month, employee_id, status, now):
    where, args = _people_scope(conn, actor, None)
    if month:
        selected = parse_month(month, karachi_today(now))
        start, end = month_bounds(selected)
        where += " AND a.shift_date BETWEEN %s AND %s"
        args.extend([start, end])
    if employee_id:
        employee = get_employee(conn, as_uuid(employee_id, "employee_id"))
        if employee is None:
            raise AppError(404, "We could not find that employee.")
        from app.permissions import assert_employee_visible

        assert_employee_visible(actor, employee, conn)
        where += " AND a.employee_id = %s"
        args.append(str(employee["id"]))
    if status:
        if status not in STATUSES:
            raise AppError(422, "Choose a valid status.", {"status": "Choose a valid status."})
        where += " AND a.status = %s"
        args.append(status)
    return where, args


def _leave_filters(actor, status, search, conn=None):
    where = ["TRUE"]
    args: list = []
    if conn is not None and actor["role"] != "CEO":
        from app.access import scope_for

        scope = scope_for(conn, actor, "leave.view_department")
        if scope == "department" and actor.get("team_id"):
            where.append("e.team_id = %s")
            args.append(str(actor["team_id"]))
        else:
            where.append("l.employee_id = %s")
            args.append(str(actor["id"]))
    elif actor["role"] == "Manager":
        where.append("e.team_id = %s")
        args.append(str(actor["team_id"]))
    elif actor["role"] == "User":
        where.append("l.employee_id = %s")
        args.append(str(actor["id"]))
    if status:
        if status not in {"Pending", "Approved", "Rejected"}:
            raise AppError(422, "Choose a valid status.", {"status": "Choose a valid status."})
        where.append("l.status = %s")
        args.append(status)
    if search:
        pattern = like(search)
        where.append("e.name ILIKE %s ESCAPE '\\'")
        args.append(pattern)
    return " AND ".join(where), args


def _candidate_filters(actor, search, status, team_id):
    where = ["TRUE"]
    args: list = []
    if actor["role"] != "CEO":
        if not actor.get("team_id"):
            where.append("FALSE")
        else:
            where.append("c.team_id = %s")
            args.append(str(actor["team_id"]))
            if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
                raise AppError(403, "You can only view candidates for your own department.")
    elif team_id:
        where.append("c.team_id = %s")
        args.append(as_uuid(team_id, "team_id"))
    if status:
        if status not in {"Scheduled", "Selected", "Rejected", "On Hold"}:
            raise AppError(422, "Choose a valid status.", {"status": "Choose a valid status."})
        where.append("c.status = %s")
        args.append(status)
    if search:
        pattern = like(search)
        where.append("(c.name ILIKE %s ESCAPE '\\' OR c.email ILIKE %s ESCAPE '\\' OR c.position ILIKE %s ESCAPE '\\')")
        args.extend([pattern, pattern, pattern])
    return " AND ".join(where), args


def _task_filters(actor, search, status, priority, overdue, assignee_id, team_id, today, conn=None):
    where = ["TRUE"]
    args: list = []
    if conn is not None and actor["role"] != "CEO":
        from app.access import scope_for

        scope = scope_for(conn, actor, "tasks.view_department")
        if scope == "department" and actor.get("team_id"):
            where.append("t.team_id = %s")
            args.append(str(actor["team_id"]))
            if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
                raise AppError(403, "You can only view your own department.")
        else:
            if assignee_id and as_uuid(assignee_id, "assignee_id") != str(actor["id"]):
                raise AppError(403, "You can only view your own tasks.")
            where.append("t.assignee_id = %s")
            args.append(str(actor["id"]))
        if scope == "department" and assignee_id:
            where.append("t.assignee_id = %s")
            args.append(as_uuid(assignee_id, "assignee_id"))
    elif actor["role"] == "User":
        if assignee_id and as_uuid(assignee_id, "assignee_id") != str(actor["id"]):
            raise AppError(403, "You can only view your own tasks.")
        where.append("t.assignee_id = %s")
        args.append(str(actor["id"]))
    elif actor["role"] == "Manager":
        where.append("t.team_id = %s")
        args.append(str(actor["team_id"]))
        if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
            raise AppError(403, "You can only view your own team.")
        if assignee_id:
            where.append("t.assignee_id = %s")
            args.append(as_uuid(assignee_id, "assignee_id"))
    else:
        if team_id:
            where.append("t.team_id = %s")
            args.append(as_uuid(team_id, "team_id"))
        if assignee_id:
            where.append("t.assignee_id = %s")
            args.append(as_uuid(assignee_id, "assignee_id"))
    if status == "unfinished":
        where.append("t.status <> 'Done'")
    elif status:
        if status not in TASK_STATUSES:
            raise AppError(422, "Choose a valid status.", {"status": "Choose a valid status."})
        where.append("t.status = %s")
        args.append(status)
    if priority:
        if priority not in {"Low", "Medium", "High"}:
            raise AppError(422, "Choose a valid priority.", {"priority": "Choose a valid priority."})
        where.append("t.priority = %s")
        args.append(priority)
    if overdue:
        where.append("t.status <> 'Done' AND t.deadline < %s")
        args.append(today)
    if search:
        pattern = like(search)
        where.append("(t.title ILIKE %s ESCAPE '\\' OR e.name ILIKE %s ESCAPE '\\')")
        args.extend([pattern, pattern])
    return " AND ".join(where), args


def _performance_scope(actor, team_id, employee_id, conn=None):
    where = ["TRUE"]
    args: list = []
    if conn is not None and actor["role"] != "CEO":
        from app.access import scope_for

        scope = scope_for(conn, actor, "performance.view_department")
        if scope == "department" and actor.get("team_id"):
            where.append("e.team_id = %s")
            args.append(str(actor["team_id"]))
        else:
            where.append("e.id = %s")
            args.append(str(actor["id"]))
    elif actor["role"] == "Manager":
        where.append("e.team_id = %s")
        args.append(str(actor["team_id"]))
        if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
            raise AppError(403, "You can only view your own team.")
    elif actor["role"] == "User":
        where.append("e.id = %s")
        args.append(str(actor["id"]))
    elif team_id:
        where.append("e.team_id = %s")
        args.append(as_uuid(team_id, "team_id"))
    if employee_id:
        employee_id = as_uuid(employee_id, "employee_id")
        if actor["role"] != "CEO" and actor["role"] != "Manager" and employee_id != str(actor["id"]):
            raise AppError(403, "You can only view your own performance.")
        if actor["role"] == "User" and employee_id != str(actor["id"]):
            raise AppError(403, "You can only view your own performance.")
        where.append("e.id = %s")
        args.append(employee_id)
    return " AND ".join(where), args


def _salary_filters(actor, month, employee_id, search, now):
    where = ["TRUE"]
    args: list = []
    if actor["role"] != "CEO":
        if employee_id and as_uuid(employee_id, "employee_id") != str(actor["id"]):
            raise AppError(403, "You can only view your own salary.")
        where.append("s.employee_id = %s")
        args.append(str(actor["id"]))
    elif employee_id:
        assert_salary_visible(actor, as_uuid(employee_id, "employee_id"))
        where.append("s.employee_id = %s")
        args.append(as_uuid(employee_id, "employee_id"))
    if month:
        selected = parse_month(month, karachi_today(now))
        where.append("s.payroll_month = %s")
        args.append(selected)
    if search:
        pattern = like(search)
        where.append("e.name ILIKE %s ESCAPE '\\'")
        args.append(pattern)
    return " AND ".join(where), args


def _announcement_filters(actor, search, conn=None):
    where = ["TRUE"]
    args: list = []
    if actor["role"] != "CEO":
        denied = False
        if conn is not None:
            from app.access import explain

            decision = explain(conn, actor, "announcements.read_department", actor.get("team_id"))
            denied = decision["source"] == "ceo" and not decision["allowed"]
        if actor.get("team_id") and not denied:
            where.append("(a.audience = 'Company' OR a.team_id = %s)")
            args.append(str(actor["team_id"]))
        else:
            where.append("a.audience = 'Company'")
    if search:
        pattern = like(search)
        where.append("(a.title ILIKE %s ESCAPE '\\' OR a.body ILIKE %s ESCAPE '\\')")
        args.extend([pattern, pattern])
    return " AND ".join(where), args


def _reviews(conn, ids, month):
    if not ids:
        return {}
    rows = conn.execute(
        "SELECT * FROM performance_reviews WHERE employee_id = ANY(%s::uuid[]) AND review_month = %s",
        (ids, month),
    ).fetchall()
    return {str(row["employee_id"]): row for row in rows}


def _task_counts(conn, ids, start, end):
    if not ids:
        return {}
    rows = conn.execute(
        """
        SELECT assignee_id,
               count(*) AS total,
               count(*) FILTER (WHERE status = 'Done') AS completed
        FROM tasks
        WHERE assignee_id = ANY(%s::uuid[]) AND deadline BETWEEN %s AND %s
        GROUP BY assignee_id
        """,
        (ids, start, end),
    ).fetchall()
    return {str(row["assignee_id"]): {"completed": row["completed"], "total": row["total"]} for row in rows}


def _has_leave(conn, employee_id, day) -> bool:
    return (
        conn.execute(
            """
            SELECT 1 FROM leave_requests
            WHERE employee_id = %s AND status = 'Approved' AND start_date <= %s AND end_date >= %s
            """,
            (str(employee_id), day, day),
        ).fetchone()
        is not None
    )


def _lock(conn, key: str) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (key,))


def _attendance_out(row) -> dict:
    return {
        "id": row["id"],
        "employee_id": row["employee_id"],
        "shift_date": row["shift_date"],
        "shift": row["shift"],
        "check_in_at": row["check_in_at"],
        "check_out_at": row["check_out_at"],
        "status": row["status"],
        "open": bool(row["check_in_at"] and not row["check_out_at"]),
        "corrected_by": row["corrected_by"],
        "corrected_at": row["corrected_at"],
        "employee_name": row.get("employee_name"),
        "team_name": row.get("team_name"),
    }


def _leave_by_id(conn, leave_id):
    return conn.execute(
        """
        SELECT l.*, e.name AS employee_name, e.team_id, t.name AS team_name, d.name AS decided_by_name
        FROM leave_requests l
        JOIN employees e ON e.id = l.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        LEFT JOIN employees d ON d.id = l.decided_by
        WHERE l.id = %s
        """,
        (str(leave_id),),
    ).fetchone()


def _candidate_row(conn, candidate_id):
    row = conn.execute(
        """
        SELECT c.*, t.name AS team_name
        FROM candidates c
        JOIN teams t ON t.id = c.team_id
        WHERE c.id = %s
        """,
        (as_uuid(candidate_id),),
    ).fetchone()
    if row is None:
        raise AppError(404, "We could not find that candidate.")
    return row


def _task_raw(conn, task_id):
    row = conn.execute("SELECT * FROM tasks WHERE id = %s", (as_uuid(task_id),)).fetchone()
    if row is None:
        raise AppError(404, "We could not find that task.")
    return row


def _task_by_id(conn, task_id, today: date):
    row = conn.execute(
        """
        SELECT t.*, e.name AS assignee_name, teams.name AS team_name
        FROM tasks t
        JOIN employees e ON e.id = t.assignee_id
        JOIN teams ON teams.id = t.team_id
        WHERE t.id = %s
        """,
        (str(task_id),),
    ).fetchone()
    return _task_out(row, today)


def _task_out(row, today: date) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "assignee_id": row["assignee_id"],
        "assignee_name": row.get("assignee_name"),
        "team_id": row["team_id"],
        "team_name": row.get("team_name"),
        "deadline": row["deadline"],
        "priority": row["priority"],
        "status": row["status"],
        "overdue": row["status"] != "Done" and row["deadline"] < today,
        "created_by": row["created_by"],
    }


def _salary_by_id(conn, salary_id):
    row = conn.execute(
        """
        SELECT s.*, e.name AS employee_name, t.name AS team_name
        FROM salary_records s
        JOIN employees e ON e.id = s.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE s.id = %s
        """,
        (str(salary_id),),
    ).fetchone()
    return _salary_out(row)


def _salary_out(row) -> dict:
    return {
        "id": row["id"],
        "employee_id": row["employee_id"],
        "employee_name": row.get("employee_name"),
        "team_name": row.get("team_name"),
        "payroll_month": row["payroll_month"],
        "base_salary": money_text(row["base_salary"]),
        "bonus": money_text(row["bonus"]),
        "advance": money_text(row["advance"]),
        "deduction": money_text(row["deduction"]),
        "net_salary": money_text(row["net_salary"]),
        "currency": "PKR",
        "version": row["version"],
    }


def _review_conflict(row) -> dict:
    return {
        "id": row["id"],
        "employee_id": row["employee_id"],
        "review_month": row["review_month"],
        "rating": row["rating"],
        "feedback": row["feedback"],
        "version": row["version"],
    }


def _announcement_by_id(conn, announcement_id):
    return conn.execute(
        """
        SELECT a.*, t.name AS team_name, e.name AS author_name
        FROM announcements a
        LEFT JOIN teams t ON t.id = a.team_id
        JOIN employees e ON e.id = a.created_by
        WHERE a.id = %s
        """,
        (str(announcement_id),),
    ).fetchone()


def _assert_task_manager(actor, task) -> None:
    if actor["role"] == "Manager" and str(task["team_id"]) != str(actor["team_id"]):
        raise AppError(403, "You can only update tasks for your own team.")


def _hhmm(value) -> str:
    if isinstance(value, str):
        return value[:5]
    return value.strftime("%H:%M")


def _shift_hours(settings, shift: str) -> str:
    key = {"Morning": ("morning_start", "morning_end"), "Evening": ("evening_start", "evening_end"), "Night": ("night_start", "night_end")}[shift]
    return f"{_hhmm(settings[key[0]])}–{_hhmm(settings[key[1]])}"


def _bucket_count(board, bucket: str) -> int:
    return sum(1 for row in board if row["bucket"] == bucket)


def _card(key, label, count, href):
    return {"key": key, "label": label, "count": count, "href": href}

