import json

from app.demo_ids import ALI, BILAL, CEO, FATIMA, HINA, MARYAM, OMAR, SALES, SUPPORT, TASK_NOTES, TASK_REPORT, USMAN
from app.limit import hit, reset
from app.permissions import MATRIX
from tests.conftest import link_login


PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def test_permission_matrix_covers_salary_and_candidates():
    assert MATRIX["salary.write"] == {"CEO"}
    assert "Manager" not in MATRIX["salary.write"]
    assert "User" not in MATRIX["candidates.manage"]
    assert MATRIX["salary.read"] == {"CEO", "Manager", "User"}


def test_employee_lists_follow_the_role(api, tokens):
    ceo = api("GET", "/api/employees?page_size=50", tokens["ceo"])
    manager = api("GET", "/api/employees?page_size=50", tokens["bilal"])
    user = api("GET", "/api/employees?search=Omar", tokens["usman"])
    assert ceo.status_code == 200
    assert {row["role"] for row in ceo.json()["items"]} >= {"CEO", "Manager", "User"}
    assert ceo.json()["total"] >= 8
    assert manager.status_code == 200
    assert {row["team_name"] for row in manager.json()["items"]} == {"Sales"}
    assert user.status_code == 200
    assert user.json()["total"] == 0
    denied = api("GET", f"/api/employees/{OMAR}", tokens["usman"])
    assert denied.status_code == 403


def test_cross_team_candidates_and_cv_are_denied(api, tokens):
    assert api("GET", "/api/candidates", tokens["usman"]).status_code == 403
    assert api("GET", f"/api/candidates/{ALI}", tokens["sara"]).status_code == 403
    assert api("GET", f"/api/candidates/{MARYAM}", tokens["bilal"]).status_code == 403
    assert api("GET", f"/api/candidates/{ALI}", tokens["bilal"]).status_code == 200
    upload = api(
        "POST",
        f"/api/candidates/{ALI}/cv",
        tokens["bilal"],
        files={"file": ("cv.pdf", PDF, "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    assert api("GET", f"/api/candidates/{ALI}/cv", tokens["sara"]).status_code == 403
    assert api("GET", f"/api/candidates/{ALI}/cv", tokens["usman"]).status_code == 403
    allowed = api("GET", f"/api/candidates/{ALI}/cv", tokens["bilal"])
    assert allowed.status_code == 200
    download = api("GET", allowed.json()["url"], tokens["bilal"])
    assert download.status_code == 200
    assert download.content.startswith(b"%PDF")


def test_salary_is_private(api, tokens):
    own = api("GET", "/api/salary", tokens["bilal"])
    assert own.status_code == 200
    assert own.json()["items"]
    assert {item["employee_id"] for item in own.json()["items"]} == {BILAL}
    own_summary = api("GET", f"/api/employees/{BILAL}/summary", tokens["bilal"])
    assert own_summary.json()["salary"]["employee_id"] == BILAL
    denied = api("GET", f"/api/salary?employee_id={USMAN}", tokens["bilal"])
    assert denied.status_code == 403
    assert "95000" not in denied.text
    assert "net_salary" not in denied.text
    searched = api("GET", "/api/salary?search=Usman", tokens["bilal"])
    assert searched.json()["total"] == 0
    hidden = api("GET", f"/api/employees/{USMAN}/summary", tokens["bilal"])
    assert hidden.status_code == 200
    assert "salary" not in hidden.json()
    assert "95000.00" not in json.dumps(hidden.json())
    visible = api("GET", f"/api/employees/{USMAN}/summary", tokens["usman"])
    assert visible.json()["salary"]["net_salary"] == "95000.00"
    assert visible.json()["salary"]["currency"] == "PKR"
    company = api("GET", f"/api/employees/{USMAN}/summary", tokens["ceo"])
    assert company.json()["salary"]["employee_id"] == USMAN
    dashboard = api("GET", "/api/dashboard", tokens["bilal"])
    body = json.dumps(dashboard.json())
    assert "net_salary" not in body
    assert "95000.00" not in body
    assert api("POST", "/api/salary", tokens["bilal"], json={
        "employee_id": USMAN,
        "month": "2026-11",
        "base_salary": "1.00",
    }).status_code == 403


def test_user_cannot_manage_tasks_or_other_teams(api, tokens):
    created = api(
        "POST",
        "/api/tasks",
        tokens["usman"],
        json={"title": "Should fail", "assignee_id": USMAN, "deadline": "2026-12-20", "priority": "Low"},
    )
    assert created.status_code == 403
    updated = api("PATCH", f"/api/tasks/{TASK_REPORT}/status", tokens["hina"], json={"status": "In Progress"})
    assert updated.status_code == 200
    assert updated.json()["overdue"] is True
    denied = api("PATCH", f"/api/tasks/{TASK_NOTES}/status", tokens["hina"], json={"status": "Done"})
    assert denied.status_code == 403
    other_team = api(
        "POST",
        "/api/tasks",
        tokens["bilal"],
        json={"title": "Wrong team", "assignee_id": OMAR, "deadline": "2026-12-20", "priority": "Low"},
    )
    assert other_team.status_code == 403


def test_announcements_reach_only_the_audience(api, tokens):
    fatima = api("GET", "/api/announcements?page_size=20", tokens["fatima"])
    titles = {item["title"] for item in fatima.json()["items"]}
    assert "Office hours reminder" in titles
    assert "Ticket review" in titles
    assert "Sales stand-up" not in titles
    bilal = {item["title"] for item in api("GET", "/api/announcements?page_size=20", tokens["bilal"]).json()["items"]}
    assert "Sales stand-up" in bilal
    assert "Ticket review" not in bilal
    assert api(
        "POST",
        "/api/announcements",
        tokens["fatima"],
        json={"title": "Not allowed", "body": "Users cannot publish.", "audience": "Team", "team_id": SUPPORT},
    ).status_code == 403
    assert api(
        "POST",
        "/api/announcements",
        tokens["bilal"],
        json={"title": "Company note", "body": "Managers cannot publish company wide.", "audience": "Company"},
    ).status_code == 403
    assert api(
        "POST",
        "/api/announcements",
        tokens["bilal"],
        json={"title": "Other team", "body": "This is the wrong team.", "audience": "Team", "team_id": SUPPORT},
    ).status_code == 403


def test_self_role_change_is_rejected_and_deactivation_blocks_the_next_request(api, tokens, sql):
    denied = api("PATCH", f"/api/employees/{USMAN}", tokens["usman"], json={"role": "CEO"})
    assert denied.status_code == 403
    still = api("GET", "/api/me", tokens["usman"])
    assert still.json()["role"] == "User"
    deactivated = api("PATCH", f"/api/employees/{FATIMA}", tokens["ceo"], json={"status": "Inactive"})
    assert deactivated.status_code == 200, deactivated.text
    blocked = api("GET", "/api/me", tokens["fatima"])
    assert blocked.status_code == 401
    assert "salary" not in blocked.text.lower()
    history = api("GET", f"/api/attendance/calendar?employee_id={FATIMA}&month=2026-12", tokens["ceo"])
    assert history.status_code == 200
    restored = api("PATCH", f"/api/employees/{FATIMA}", tokens["ceo"], json={"status": "Active"})
    assert restored.status_code == 200
    assert api("GET", "/api/me", tokens["fatima"]).status_code == 401
    with sql() as conn:
        conn.execute("UPDATE sessions SET revoked_at = NULL WHERE employee_id = %s", (FATIMA,))
    assert api("GET", "/api/me", tokens["fatima"]).status_code == 200
    with sql() as conn:
        audit = conn.execute(
            "SELECT action FROM audit_log WHERE record_id = %s AND action = 'role_change'",
            (FATIMA,),
        ).fetchall()
    assert audit


def test_dashboard_counts_match_filtered_lists(api, tokens):
    dashboard = api("GET", "/api/dashboard", tokens["ceo"])
    assert dashboard.status_code == 200, dashboard.text
    cards = {card["key"]: card for card in dashboard.json()["cards"]}
    employees = api("GET", "/api/employees?status=Active&page_size=1", tokens["ceo"])
    assert cards["active_employees"]["count"] == employees.json()["total"]
    for key, bucket in ("present_today", "present"), ("absent_today", "absent"), ("on_leave_today", "leave"):
        listed = api("GET", f"/api/attendance/today?bucket={bucket}&page_size=100", tokens["ceo"])
        assert cards[key]["count"] == listed.json()["total"]
    interviews = api("GET", "/api/candidates?status=Scheduled&page_size=1", tokens["ceo"])
    tasks = api("GET", "/api/tasks?status=unfinished&page_size=1", tokens["ceo"])
    leaves = api("GET", "/api/leaves?status=Pending&page_size=1", tokens["ceo"])
    assert cards["pending_interviews"]["count"] == interviews.json()["total"]
    assert cards["unfinished_tasks"]["count"] == tasks.json()["total"]
    assert cards["pending_leaves"]["count"] == leaves.json()["total"]
    manager = api("GET", "/api/dashboard", tokens["sara"])
    manager_cards = {card["key"]: card["count"] for card in manager.json()["cards"]}
    team_tasks = api("GET", "/api/tasks?status=unfinished&page_size=1", tokens["sara"])
    assert manager_cards["unfinished_tasks"] == team_tasks.json()["total"]
    assert "pending_interviews" not in manager_cards


def test_leave_review_cannot_be_self_or_cross_team(api, tokens):
    created = api(
        "POST",
        "/api/leaves",
        tokens["usman"],
        json={"leave_type": "Sick", "start_date": "2026-12-28", "end_date": "2026-12-28", "reason": "Clinic visit"},
    )
    assert created.status_code == 200, created.text
    leave_id = created.json()["id"]
    assert api("POST", f"/api/leaves/{leave_id}/decision", tokens["usman"], json={"decision": "Approved"}).status_code == 403
    assert api("POST", f"/api/leaves/{leave_id}/decision", tokens["sara"], json={"decision": "Approved"}).status_code == 403
    assert api("GET", "/api/leaves?status=Pending&page_size=50", tokens["sara"]).json()["items"]
    assert all(item["id"] != leave_id for item in api("GET", "/api/leaves?status=Pending&page_size=50", tokens["sara"]).json()["items"])


def test_invalid_file_is_rejected(api, tokens):
    rejected = api(
        "POST",
        f"/api/employees/{CEO}/photo",
        tokens["ceo"],
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert rejected.status_code == 400
    saved = api(
        "POST",
        f"/api/employees/{CEO}/photo",
        tokens["ceo"],
        files={"file": ("me.png", PNG, "image/png")},
    )
    assert saved.status_code == 200, saved.text


def test_profile_photo_is_private_and_not_stored_as_a_url(api, tokens):
    saved = api(
        "POST",
        f"/api/employees/{USMAN}/photo",
        tokens["usman"],
        files={"file": ("me.png", PNG, "image/png")},
    )
    assert saved.status_code == 200, saved.text
    record = api("GET", f"/api/employees/{USMAN}", tokens["usman"]).json()
    assert record["photo_file_id"]
    assert "url" not in record
    assert "http" not in json.dumps(record)
    assert api("GET", f"/api/employees/{USMAN}/photo", tokens["sara"]).status_code == 403
    issued = api("GET", f"/api/employees/{USMAN}/photo", tokens["ceo"])
    assert issued.status_code == 200, issued.text
    body = issued.json()
    assert body["expires_in"] == 60
    assert body["url"]
    before = record["photo_file_id"]
    rejected = api(
        "POST",
        f"/api/employees/{USMAN}/photo",
        tokens["usman"],
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert rejected.status_code == 400
    again = api("GET", f"/api/employees/{USMAN}", tokens["usman"]).json()
    assert again["photo_file_id"] == before


def test_rate_limiter_blocks_the_next_call():
    reset()
    hit("demo", 2, 60)
    hit("demo", 2, 60)
    try:
        hit("demo", 2, 60)
        raised = False
    except Exception as exc:
        raised = True
        assert exc.status == 429
    assert raised


def test_net_salary_is_calculated_on_the_server(api, tokens, sql):
    employee_id, token = _new_employee(api, tokens, sql, "Payroll Tester", "payroll.tester@westcrewnetworks.com", SALES)
    created = api(
        "POST",
        "/api/salary",
        tokens["ceo"],
        json={
            "employee_id": employee_id,
            "month": "2026-11",
            "base_salary": "100.00",
            "bonus": "20.50",
            "advance": "10.00",
            "deduction": "0.25",
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["net_salary"] == "110.25"
    assert created.json()["currency"] == "PKR"
    own = api("GET", "/api/salary?month=2026-11", token)
    assert own.json()["items"][0]["net_salary"] == "110.25"
    with sql() as conn:
        audit = conn.execute(
            "SELECT actor_id, action, record_id FROM audit_log WHERE record_id = %s",
            (created.json()["id"],),
        ).fetchone()
    assert audit["action"] == "salary_edit"
    assert str(audit["actor_id"]) == CEO
    assert "110.25" not in " ".join(str(value) for value in audit.values())


def test_salary_amounts_are_not_logged(api, tokens, sql, caplog):
    employee_id, _token = _new_employee(api, tokens, sql, "Quiet Payroll", "quiet.payroll@westcrewnetworks.com", SUPPORT)
    with caplog.at_level("INFO", logger="westcrew"):
        response = api(
            "POST",
            "/api/salary",
            tokens["ceo"],
            json={"employee_id": employee_id, "month": "2026-10", "base_salary": "123456.78"},
        )
    assert response.status_code == 200, response.text
    assert "123456.78" not in caplog.text


def _new_employee(api, tokens, sql, name, email, team_id, shift="Morning"):
    response = api(
        "POST",
        "/api/employees",
        tokens["ceo"],
        json={
            "name": name,
            "email": email,
            "phone": "+92 300 5550199",
            "role": "User",
            "team_id": team_id,
            "joining_date": "2025-01-01",
            "shift": shift,
        },
    )
    assert response.status_code == 200, response.text
    employee_id = response.json()["id"]
    return employee_id, link_login(sql, employee_id)


def test_reused_connections_keep_schema_timezone_and_lock_timeout():
    from app.db import tx

    def read(conn):
        return conn.execute(
            """
            SELECT current_setting('search_path') AS sp,
                   current_setting('TimeZone') AS tz,
                   current_setting('lock_timeout') AS lk
            """
        ).fetchone()

    with tx(readonly=True) as conn:
        first = read(conn)
    with tx(readonly=True) as conn:
        second = read(conn)
    assert "crm_test" in first["sp"]
    assert first["tz"] == "UTC"
    assert str(first["lk"]).startswith("8")
    assert (second["sp"], second["tz"], second["lk"]) == (first["sp"], first["tz"], first["lk"])


def test_tasks_teams_and_leave_use_two_database_round_trips(api, tokens):
    tasks = api("GET", "/api/tasks?page_size=20", tokens["ceo"])
    assert tasks.status_code == 200, tasks.text
    assert int(tasks.headers["X-DB-Trips"]) == 2
    assert int(tasks.headers["X-DB-Statements"]) == 3
    teams = api("GET", "/api/teams", tokens["ceo"])
    assert teams.status_code == 200, teams.text
    assert int(teams.headers["X-DB-Trips"]) == 2
    leaves = api("GET", "/api/leaves?page_size=20", tokens["ceo"])
    assert leaves.status_code == 200, leaves.text
    assert int(leaves.headers["X-DB-Trips"]) == 2


def test_performance_counts_are_not_multiplied_by_joins(api, tokens):
    report = api("GET", "/api/performance?month=2026-12", tokens["ceo"])
    assert report.status_code == 200, report.text
    assert int(report.headers["X-DB-Trips"]) == 3
    before = api("GET", f"/api/performance?month=2026-12&employee_id={USMAN}", tokens["ceo"]).json()["items"][0]
    for title in ("Layout count one", "Layout count two"):
        created = api(
            "POST",
            "/api/tasks",
            tokens["ceo"],
            json={"title": title, "assignee_id": USMAN, "deadline": "2026-12-20", "priority": "Low"},
        )
        assert created.status_code == 200, created.text
    after = api("GET", f"/api/performance?month=2026-12&employee_id={USMAN}", tokens["ceo"]).json()["items"][0]
    assert after["tasks_total"] == before["tasks_total"] + 2
    assert after["attendance_percentage"] == before["attendance_percentage"]
