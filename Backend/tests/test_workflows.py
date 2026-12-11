import threading
import uuid
from datetime import datetime, timedelta, timezone

from tests.conftest import link_login

UTC = timezone.utc


def test_overnight_shift_checkout_belongs_to_the_check_in_day(api, tokens, sql):
    _employee, token = _user(api, tokens, sql, "Night Tester", "night.tester@westcrewnetworks.com", "Night")
    check_in = api("POST", "/api/attendance/check-in", token, headers={"X-Test-Now": "2026-12-07T16:00:00+00:00"})
    assert check_in.status_code == 200, check_in.text
    assert check_in.json()["record"]["shift_date"] == "2026-12-07"
    assert check_in.json()["record"]["status"] == "Present"
    assert check_in.json()["record"]["open"] is True
    check_out = api("POST", "/api/attendance/check-out", token, headers={"X-Test-Now": "2026-12-08T01:00:00+00:00"})
    assert check_out.status_code == 200, check_out.text
    assert check_out.json()["record"]["shift_date"] == "2026-12-07"
    assert check_out.json()["record"]["status"] == "Present"
    assert check_out.json()["record"]["open"] is False
    with sql() as conn:
        count = conn.execute("SELECT count(*) AS n FROM attendance WHERE employee_id = %s", (_employee,)).fetchone()["n"]
    assert count == 1


def test_late_and_half_day_use_the_shared_rules(api, tokens, sql):
    late_employee, late_token = _user(api, tokens, sql, "Late Tester", "late.tester@westcrewnetworks.com", "Night")
    late = api("POST", "/api/attendance/check-in", late_token, headers={"X-Test-Now": "2026-12-07T16:20:00+00:00"})
    assert late.json()["record"]["status"] == "Late"
    short_employee, short_token = _user(api, tokens, sql, "Short Tester", "short.tester@westcrewnetworks.com", "Night")
    assert api("POST", "/api/attendance/check-in", short_token, headers={"X-Test-Now": "2026-12-07T16:00:00+00:00"}).status_code == 200
    half = api("POST", "/api/attendance/check-out", short_token, headers={"X-Test-Now": "2026-12-07T18:00:00+00:00"})
    assert half.status_code == 200, half.text
    assert half.json()["record"]["status"] == "Half Day"
    assert late_employee != short_employee


def test_absence_starts_only_after_the_cutoff(api, tokens, sql):
    morning_id, _token = _user(api, tokens, sql, "Cutoff Tester", "cutoff.tester@westcrewnetworks.com", "Morning")
    night_id, _night = _user(api, tokens, sql, "Night Cutoff", "night.cutoff@westcrewnetworks.com", "Night")
    early = api(
        "GET",
        "/api/attendance/today?bucket=absent&page_size=100",
        tokens["ceo"],
        headers={"X-Test-Now": "2026-12-10T04:10:00+00:00"},
    )
    early_ids = {item["employee_id"] for item in early.json()["items"]}
    assert morning_id not in early_ids
    later = api(
        "GET",
        "/api/attendance/today?bucket=absent&page_size=100",
        tokens["ceo"],
        headers={"X-Test-Now": "2026-12-10T04:20:00+00:00"},
    )
    later_ids = {item["employee_id"] for item in later.json()["items"]}
    assert morning_id in later_ids
    due = api(
        "GET",
        "/api/attendance/today?bucket=not_due&page_size=100",
        tokens["ceo"],
        headers={"X-Test-Now": "2026-12-10T04:20:00+00:00"},
    )
    assert night_id in {item["employee_id"] for item in due.json()["items"]}


def test_attendance_percentage_is_the_same_on_every_screen(api, tokens, sql):
    employee_id, token = _user(api, tokens, sql, "Percent Tester", "percent.tester@westcrewnetworks.com", "Morning")
    with sql() as conn:
        for day in (1, 2, 3, 7, 8, 10):
            conn.execute(
                """
                INSERT INTO attendance (id, employee_id, shift_date, shift, check_in_at, status)
                VALUES (%s, %s, %s, 'Morning', %s, 'Present')
                """,
                (str(uuid.uuid4()), employee_id, f"2026-12-{day:02d}", datetime(2026, 12, day, 4, 5, tzinfo=UTC)),
            )
        conn.execute(
            """
            INSERT INTO leave_requests (id, employee_id, leave_type, start_date, end_date, reason, status, decided_by, decided_at)
            VALUES (%s, %s, 'Annual', '2026-12-09', '2026-12-09', 'Family visit', 'Approved', %s, now())
            """,
            (str(uuid.uuid4()), employee_id, _ceo_id()),
        )
    headers = {"X-Test-Now": "2026-12-10T10:00:00+00:00"}
    calendar = api("GET", f"/api/attendance/calendar?employee_id={employee_id}&month=2026-12", token, headers=headers)
    summary = api("GET", f"/api/employees/{employee_id}/summary?month=2026-12", token, headers=headers)
    performance = api("GET", f"/api/performance?month=2026-12&employee_id={employee_id}", token, headers=headers)
    assert calendar.status_code == 200, calendar.text
    percentages = [
        calendar.json()["percentage"],
        summary.json()["attendance_percentage"],
        performance.json()["items"][0]["attendance_percentage"],
    ]
    assert percentages == [85.7, 85.7, 85.7]
    assert "deadline" in performance.json()["rule"].lower()
    original = api("GET", "/api/settings", tokens["ceo"]).json()
    try:
        changed = dict(original)
        changed["leave_counts_as_present"] = True
        saved = api("PUT", "/api/settings", tokens["ceo"], json=_settings_body(changed))
        assert saved.status_code == 200, saved.text
        again = api("GET", f"/api/attendance/calendar?employee_id={employee_id}&month=2026-12", token, headers=headers)
        report = api("GET", f"/api/performance?month=2026-12&employee_id={employee_id}", tokens["ceo"], headers=headers)
        assert again.json()["percentage"] == 87.5
        assert report.json()["items"][0]["attendance_percentage"] == 87.5
    finally:
        restored = api("PUT", "/api/settings", tokens["ceo"], json=_settings_body(original))
        assert restored.status_code == 200, restored.text


def test_simultaneous_check_ins_create_one_record(api, tokens, sql):
    employee_id, token = _user(api, tokens, sql, "Double In", "double.in@westcrewnetworks.com", "Morning")
    results = _race(lambda: api("POST", "/api/attendance/check-in", token, headers={"X-Test-Now": "2026-12-11T04:10:00+00:00"}))
    assert sorted(result.status_code for result in results) == [200, 200]
    assert sum(1 for result in results if result.json()["already_checked_in"]) == 1
    with sql() as conn:
        count = conn.execute(
            "SELECT count(*) AS n FROM attendance WHERE employee_id = %s AND shift_date = '2026-12-11'",
            (employee_id,),
        ).fetchone()["n"]
    assert count == 1


def test_simultaneous_checkouts_close_the_shift_once(api, tokens, sql):
    employee_id, token = _user(api, tokens, sql, "Double Out", "double.out@westcrewnetworks.com", "Morning")
    opened = api("POST", "/api/attendance/check-in", token, headers={"X-Test-Now": "2026-12-11T04:05:00+00:00"})
    assert opened.status_code == 200, opened.text
    results = _race(lambda: api("POST", "/api/attendance/check-out", token, headers={"X-Test-Now": "2026-12-11T12:00:00+00:00"}))
    codes = sorted(result.status_code for result in results)
    assert codes == [200, 409]
    assert any(result.status_code == 409 and "already checked out" in result.json()["message"].lower() for result in results)
    with sql() as conn:
        row = conn.execute("SELECT check_out_at FROM attendance WHERE employee_id = %s", (employee_id,)).fetchone()
    assert row["check_out_at"] is not None


def test_simultaneous_leave_decisions_keep_the_first(api, tokens):
    created = api(
        "POST",
        "/api/leaves",
        tokens["hina"],
        json={"leave_type": "Annual", "start_date": "2026-12-29", "end_date": "2026-12-29", "reason": "Travel day"},
    )
    assert created.status_code == 200, created.text
    leave_id = created.json()["id"]

    def decide(token, decision):
        return api("POST", f"/api/leaves/{leave_id}/decision", token, json={"decision": decision})

    results = _race_pair(lambda: decide(tokens["bilal"], "Approved"), lambda: decide(tokens["ceo"], "Rejected"))
    codes = sorted(result.status_code for result in results)
    assert codes == [200, 409]
    conflict = next(result for result in results if result.status_code == 409)
    assert conflict.json()["message"] == "This request has already been processed."
    final = api("GET", "/api/leaves?page_size=50", tokens["ceo"])
    saved = next(item for item in final.json()["items"] if item["id"] == leave_id)
    assert saved["status"] in {"Approved", "Rejected"}
    assert saved["decided_by"]


def test_salary_and_performance_conflicts_ask_for_a_reload(api, tokens, sql):
    employee_id, _token = _user(api, tokens, sql, "Conflict Tester", "conflict.tester@westcrewnetworks.com", "Morning")
    created = api(
        "POST",
        "/api/salary",
        tokens["ceo"],
        json={"employee_id": employee_id, "month": "2026-09", "base_salary": "50000"},
    )
    assert created.status_code == 200, created.text
    duplicate = api(
        "POST",
        "/api/salary",
        tokens["ceo"],
        json={"employee_id": employee_id, "month": "2026-09", "base_salary": "60000"},
    )
    assert duplicate.status_code == 409
    salary_id = created.json()["id"]
    body = {"base_salary": "51000", "bonus": "0", "advance": "0", "deduction": "0", "version": 1}
    other = dict(body, base_salary="52000")
    results = _race_pair(
        lambda: api("PUT", f"/api/salary/{salary_id}", tokens["ceo"], json=body),
        lambda: api("PUT", f"/api/salary/{salary_id}", tokens["ceo"], json=other),
    )
    assert sorted(result.status_code for result in results) == [200, 409]
    conflict = next(result for result in results if result.status_code == 409)
    assert conflict.json()["message"] == "This record was changed by someone else. Reload the latest version."
    with sql() as conn:
        count = conn.execute(
            "SELECT count(*) AS n FROM salary_records WHERE employee_id = %s AND payroll_month = '2026-09-01'",
            (employee_id,),
        ).fetchone()["n"]
    assert count == 1
    first = {"employee_id": employee_id, "month": "2026-09", "rating": 4, "feedback": "Steady month."}
    second = {"employee_id": employee_id, "month": "2026-09", "rating": 5, "feedback": "Strong month."}
    reviews = _race_pair(
        lambda: api("PUT", "/api/performance", tokens["bilal"], json=first),
        lambda: api("PUT", "/api/performance", tokens["ceo"], json=second),
    )
    assert sorted(result.status_code for result in reviews) == [200, 409]
    with sql() as conn:
        review_count = conn.execute(
            "SELECT count(*) AS n FROM performance_reviews WHERE employee_id = %s AND review_month = '2026-09-01'",
            (employee_id,),
        ).fetchone()["n"]
    assert review_count == 1
    saved = next(result.json() for result in reviews if result.status_code == 200)
    version = saved["version"]
    raced = _race_pair(
        lambda: api("PUT", "/api/performance", tokens["bilal"], json={**first, "version": version, "rating": 3}),
        lambda: api("PUT", "/api/performance", tokens["ceo"], json={**second, "version": version, "rating": 2}),
    )
    assert sorted(result.status_code for result in raced) == [200, 409]
    assert next(result for result in raced if result.status_code == 409).json()["message"] == (
        "This record was changed by someone else. Reload the latest version."
    )


def test_no_duplicate_attendance_rows(sql):
    with sql() as conn:
        duplicates = conn.execute(
            """
            SELECT count(*) AS n FROM (
                SELECT employee_id, shift_date
                FROM attendance
                GROUP BY employee_id, shift_date
                HAVING count(*) > 1
            ) duplicates
            """
        ).fetchone()["n"]
    assert duplicates == 0


def _user(api, tokens, sql, name, email, shift):
    from app.demo_ids import SALES

    response = api(
        "POST",
        "/api/employees",
        tokens["ceo"],
        json={
            "name": name,
            "email": email,
            "phone": "+92 300 5550188",
            "role": "User",
            "team_id": SALES,
            "joining_date": "2025-01-01",
            "shift": shift,
        },
    )
    assert response.status_code == 200, response.text
    employee_id = response.json()["id"]
    return employee_id, link_login(sql, employee_id)


def _ceo_id():
    from app.demo_ids import CEO

    return CEO


def _settings_body(settings):
    return {
        "morning_start": settings["morning_start"],
        "morning_end": settings["morning_end"],
        "evening_start": settings["evening_start"],
        "evening_end": settings["evening_end"],
        "night_start": settings["night_start"],
        "night_end": settings["night_end"],
        "grace_minutes": settings["grace_minutes"],
        "half_day_hours": settings["half_day_hours"],
        "weekly_offs": settings["weekly_offs"],
        "leave_counts_as_present": settings["leave_counts_as_present"],
    }


def _race(call):
    return _race_pair(call, call)


def _race_pair(first, second):
    barrier = threading.Barrier(2)
    results = []
    errors = []

    def run(call):
        try:
            barrier.wait(timeout=15)
            results.append(call())
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(first,)), threading.Thread(target=run, args=(second,))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=40)
    assert not errors, errors
    assert len(results) == 2
    return results
