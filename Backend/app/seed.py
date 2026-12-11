import uuid
from datetime import datetime, time, timedelta

from app.config import get_settings
from app.demo_ids import (
    ALI,
    BILAL,
    CEO,
    EMPLOYEES,
    FATIMA,
    HINA,
    KAMRAN,
    MARYAM,
    OMAR,
    SALES,
    SARA,
    SUPPORT,
    TASK_NOTES,
    TASK_ONBOARDING,
    TASK_REPORT,
    TASK_SCRIPTS,
    TASK_TARGETS,
    TEAMS,
    USMAN,
    ZAIN,
)
from app.migrate import apply_migrations, migration_connect
from app.slugs import next_slug
from app.timeutil import KARACHI, UTC


def ensure_not_production() -> None:
    if get_settings().app_env == "production":
        raise SystemExit("Demo seed is disabled in production.")


def seed(schema: str | None = None) -> None:
    ensure_not_production()
    schema = schema or get_settings().db_schema
    apply_migrations(schema)
    conn = migration_connect()
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', %s, true)", (schema,))
            conn.execute("SELECT set_config('TimeZone', 'UTC', true)")
            _clear(conn)
            _insert(conn)
            _assert_shape(conn)
    finally:
        conn.close()


def _clear(conn) -> None:
    ids = EMPLOYEES
    conn.execute("DELETE FROM audit_log WHERE actor_id = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM announcements WHERE created_by = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM salary_records WHERE employee_id = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM performance_reviews WHERE employee_id = ANY(%s::uuid[])", (ids,))
    conn.execute(
        "DELETE FROM tasks WHERE assignee_id = ANY(%s::uuid[]) OR created_by = ANY(%s::uuid[])",
        (ids, ids),
    )
    conn.execute("DELETE FROM candidates WHERE id = ANY(%s::uuid[])", ([ALI, MARYAM, KAMRAN],))
    conn.execute("UPDATE employees SET photo_file_id = NULL, photo_url = NULL WHERE id = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM files WHERE uploaded_by = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM leave_requests WHERE employee_id = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM attendance WHERE employee_id = ANY(%s::uuid[])", (ids,))
    conn.execute("UPDATE teams SET manager_id = NULL WHERE id = ANY(%s::uuid[])", (TEAMS,))
    conn.execute("DELETE FROM employees WHERE id = ANY(%s::uuid[])", (ids,))
    conn.execute("DELETE FROM teams WHERE id = ANY(%s::uuid[])", (TEAMS,))


def _insert(conn) -> None:
    today = datetime.now(KARACHI).date()
    conn.execute("INSERT INTO teams (id, name) VALUES (%s, 'Sales'), (%s, 'Support')", (SALES, SUPPORT))
    people = [
        (CEO, None, "Ayesha Rahman", "ceo@westcrewnetworks.com", "+92 300 1000001", "CEO", "2024-01-15", "Morning"),
        (BILAL, SALES, "Bilal Ahmed", "bilal@westcrewnetworks.com", "+92 300 1000002", "Manager", "2024-03-01", "Morning"),
        (SARA, SUPPORT, "Sara Malik", "sara@westcrewnetworks.com", "+92 300 1000003", "Manager", "2024-03-01", "Morning"),
        (USMAN, SALES, "Usman Ali", "usman@westcrewnetworks.com", "+92 300 1000004", "User", "2025-06-01", "Morning"),
        (HINA, SALES, "Hina Raza", "hina@westcrewnetworks.com", "+92 300 1000005", "User", "2025-07-01", "Evening"),
        (ZAIN, SALES, "Zain Iqbal", "zain@westcrewnetworks.com", "+92 300 1000006", "User", "2025-08-01", "Morning"),
        (OMAR, SUPPORT, "Omar Farooq", "omar@westcrewnetworks.com", "+92 300 1000007", "User", "2025-09-01", "Morning"),
        (FATIMA, SUPPORT, "Fatima Noor", "fatima@westcrewnetworks.com", "+92 300 1000008", "User", "2025-10-01", "Night"),
    ]
    for person in people:
        conn.execute(
            """
            INSERT INTO employees
                (id, team_id, name, email, phone, role, joining_date, shift, status, slug)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Active', %s)
            """,
            (person[0], person[1], person[2], person[3], person[4], person[5], person[6], person[7], next_slug(conn, person[2])),
        )
    conn.execute("UPDATE teams SET manager_id = %s WHERE id = %s", (BILAL, SALES))
    conn.execute("UPDATE teams SET manager_id = %s WHERE id = %s", (SARA, SUPPORT))
    conn.execute(
        """
        INSERT INTO holidays (id, holiday_date, name)
        VALUES (%s, %s, 'Quaid-e-Azam Day')
        ON CONFLICT ON CONSTRAINT holidays_date_unique DO NOTHING
        """,
        (str(uuid.uuid4()), f"{today.year}-12-25"),
    )
    _attendance(conn, today)
    conn.execute(
        """
        INSERT INTO leave_requests (id, employee_id, leave_type, start_date, end_date, reason, status, decided_by, decided_at)
        VALUES (%s, %s, 'Annual', %s, %s, 'Family visit', 'Approved', %s, now())
        """,
        (str(uuid.uuid4()), ZAIN, today, today + timedelta(days=1), BILAL),
    )
    for employee_id, team, start in (
        (USMAN, SALES, today + timedelta(days=10)),
        (HINA, SALES, today + timedelta(days=12)),
        (OMAR, SUPPORT, today + timedelta(days=14)),
    ):
        conn.execute(
            """
            INSERT INTO leave_requests (id, employee_id, leave_type, start_date, end_date, reason, status)
            VALUES (%s, %s, 'Annual', %s, %s, 'Personal work', 'Pending')
            """,
            (str(uuid.uuid4()), employee_id, start, start + timedelta(days=1)),
        )
    conn.execute(
        """
        INSERT INTO candidates
            (id, name, phone, email, position, team_id, interview_at, status, joining, remarks, created_by)
        VALUES
            (%s, 'Ali Hassan', '+92 321 2000001', 'ali.hassan@example.com', 'Sales Executive', %s, %s, 'Scheduled', 'Not Joined', 'First interview', %s),
            (%s, 'Maryam Shah', '+92 321 2000002', 'maryam.shah@example.com', 'Support Specialist', %s, %s, 'Selected', 'Not Joined', 'Strong communication', %s),
            (%s, 'Kamran Butt', '+92 321 2000003', 'kamran.butt@example.com', 'Sales Executive', %s, %s, 'On Hold', 'Not Joined', 'Waiting for references', %s)
        """,
        (
            ALI, SALES, _at(today + timedelta(days=2), 11, 0), BILAL,
            MARYAM, SUPPORT, _at(today + timedelta(days=1), 15, 0), SARA,
            KAMRAN, SALES, _at(today + timedelta(days=3), 11, 30), BILAL,
        ),
    )
    tasks = [
        (TASK_ONBOARDING, "Complete onboarding checklist", USMAN, SALES, today + timedelta(days=2), "High", "In Progress", BILAL),
        (TASK_REPORT, "Send the weekly sales report", HINA, SALES, today - timedelta(days=1), "Medium", "Pending", BILAL),
        (TASK_NOTES, "Update interview notes", OMAR, SUPPORT, today - timedelta(days=2), "Low", "Done", SARA),
        (TASK_SCRIPTS, "Prepare support scripts", FATIMA, SUPPORT, today + timedelta(days=5), "High", "Pending", SARA),
        (TASK_TARGETS, "Review December targets", ZAIN, SALES, today + timedelta(days=1), "Medium", "In Progress", BILAL),
    ]
    for task in tasks:
        conn.execute(
            """
            INSERT INTO tasks (id, title, assignee_id, team_id, deadline, priority, status, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            task,
        )
    month = today.replace(day=1)
    salaries = [
        (CEO, "450000.00"),
        (BILAL, "180000.00"),
        (SARA, "180000.00"),
        (USMAN, "95000.00"),
        (HINA, "90000.00"),
        (ZAIN, "88000.00"),
        (OMAR, "85000.00"),
        (FATIMA, "92000.00"),
    ]
    for employee_id, base in salaries:
        conn.execute(
            """
            INSERT INTO salary_records
                (id, employee_id, payroll_month, base_salary, bonus, advance, deduction, net_salary, updated_by)
            VALUES (%s, %s, %s, %s, 0, 0, 0, %s, %s)
            """,
            (str(uuid.uuid4()), employee_id, month, base, base, CEO),
        )
    conn.execute(
        """
        INSERT INTO performance_reviews (id, employee_id, review_month, rating, feedback, reviewed_by, version)
        VALUES (%s, %s, %s, 4, 'Reliable onboarding progress.', %s, 1)
        """,
        (str(uuid.uuid4()), USMAN, month, BILAL),
    )
    notes = [
        ("Office hours reminder", "The front desk closes at 6 PM. Night shift signs in from the side entrance.", "Company", None, CEO),
        ("Sales stand-up", "Sales stand-up stays at 10 AM this week.", "Team", SALES, BILAL),
        ("Ticket review", "Support ticket review is on Friday afternoon.", "Team", SUPPORT, SARA),
    ]
    for title, body, audience, team_id, author in notes:
        conn.execute(
            """
            INSERT INTO announcements (id, title, body, audience, team_id, created_by)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (str(uuid.uuid4()), title, body, audience, team_id, author),
        )


def _attendance(conn, today) -> None:
    start = today.replace(day=1)
    day = start
    weekday_number = 0
    while day < today:
        if day.isoweekday() < 6 and day.isoformat() != f"{today.year}-12-25":
            weekday_number += 1
            for employee_id, shift, start_hour in (
                (BILAL, "Morning", 9),
                (SARA, "Morning", 9),
                (USMAN, "Morning", 9),
                (HINA, "Evening", 14),
                (ZAIN, "Morning", 9),
                (OMAR, "Morning", 9),
                (FATIMA, "Night", 21),
                (CEO, "Morning", 9),
            ):
                if employee_id == OMAR and weekday_number == 2:
                    continue
                if employee_id == USMAN and weekday_number == 1:
                    _row(conn, employee_id, day, shift, start_hour, 0, 3, "Half Day")
                    continue
                late = employee_id == HINA and weekday_number == 1
                if shift == "Night":
                    _night(conn, employee_id, day)
                else:
                    minute = 30 if late else 4
                    _row(conn, employee_id, day, shift, start_hour, minute, 8, "Late" if late else "Present")
        day += timedelta(days=1)
    if today.isoweekday() < 6:
        for employee_id, shift, hour in (
            (CEO, "Morning", 9),
            (BILAL, "Morning", 9),
            (SARA, "Morning", 9),
            (HINA, "Evening", 14),
            (OMAR, "Morning", 9),
        ):
            _row(conn, employee_id, today, shift, hour, 5, None, "Present")


def _row(conn, employee_id, day, shift, hour, minute, hours_worked, status) -> None:
    check_in = datetime.combine(day, time(hour, minute), tzinfo=KARACHI).astimezone(UTC)
    check_out = None
    if hours_worked is not None:
        check_out = check_in + timedelta(hours=hours_worked)
    conn.execute(
        """
        INSERT INTO attendance (id, employee_id, shift_date, shift, check_in_at, check_out_at, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (str(uuid.uuid4()), employee_id, day, shift, check_in, check_out, status),
    )


def _night(conn, employee_id, day) -> None:
    check_in = datetime.combine(day, time(21, 0), tzinfo=KARACHI).astimezone(UTC)
    check_out = datetime.combine(day + timedelta(days=1), time(6, 0), tzinfo=KARACHI).astimezone(UTC)
    conn.execute(
        """
        INSERT INTO attendance (id, employee_id, shift_date, shift, check_in_at, check_out_at, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'Present')
        """,
        (str(uuid.uuid4()), employee_id, day, "Night", check_in, check_out),
    )


def _at(day, hour, minute) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=KARACHI)


def _assert_shape(conn) -> None:
    counts = {
        "CEO": conn.execute("SELECT count(*) AS n FROM employees WHERE role = 'CEO'").fetchone()["n"],
        "Manager": conn.execute("SELECT count(*) AS n FROM employees WHERE role = 'Manager'").fetchone()["n"],
        "User": conn.execute("SELECT count(*) AS n FROM employees WHERE role = 'User'").fetchone()["n"],
        "candidates": conn.execute("SELECT count(*) AS n FROM candidates").fetchone()["n"],
        "tasks": conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"],
        "teams": conn.execute("SELECT count(*) AS n FROM teams").fetchone()["n"],
    }
    expected = {"CEO": 1, "Manager": 2, "User": 5, "candidates": 3, "tasks": 5, "teams": 2}
    if counts != expected:
        raise RuntimeError(f"Demo seed counts were {counts}, expected {expected}.")


if __name__ == "__main__":
    seed()
    print(f"Demo data ready in schema {get_settings().db_schema}.")
