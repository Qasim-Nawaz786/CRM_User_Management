"""Department membership, CEO access decisions, and one-post announcements."""

from app.demo_ids import FATIMA, SALES
from tests.conftest import link_login


def _person(name, email, team_id):
    return {
        "name": name,
        "email": email,
        "phone": "+92 300 5550199",
        "role": "User",
        "team_id": team_id,
        "joining_date": "2026-01-02",
        "shift": "Morning",
    }


def test_department_access_delegation_and_announcement(api, tokens, sql):
    created = api("POST", "/api/teams", tokens["ceo"], json={"name": "Dispatch"})
    assert created.status_code == 200, created.text
    department_id = created.json()["id"]

    first = api("POST", "/api/employees", tokens["ceo"], json=_person("Nadia Khan", "nadia.dispatch@westcrewnetworks.com", department_id))
    second = api("POST", "/api/employees", tokens["ceo"], json=_person("Imran Shah", "imran.dispatch@westcrewnetworks.com", department_id))
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    manager_id = first.json()["id"]
    member_id = second.json()["id"]

    appointed = api("POST", f"/api/teams/{department_id}/manager", tokens["ceo"], json={"employee_id": manager_id})
    assert appointed.status_code == 200, appointed.text
    assert appointed.json()["department"]["manager_id"] == manager_id
    assert appointed.json()["department"]["member_count"] == 2

    manager_token = link_login(sql, manager_id)
    member_token = link_login(sql, member_id)

    view = api(
        "PUT",
        f"/api/employees/{manager_id}/access",
        tokens["ceo"],
        json={"action": "attendance.view_department", "effect": "allow", "can_delegate": True},
    )
    correct = api(
        "PUT",
        f"/api/employees/{manager_id}/access",
        tokens["ceo"],
        json={"action": "attendance.correct", "effect": "allow", "can_delegate": False},
    )
    assert view.status_code == 200, view.text
    assert correct.status_code == 200, correct.text
    rows = {row["action"]: row for row in correct.json()["items"]}
    assert rows["attendance.view_department"]["can_delegate"] is True
    assert rows["attendance.view_department"]["source"] == "ceo"
    assert rows["attendance.correct"]["source"] == "ceo"
    assert rows["attendance.correct"]["can_delegate"] is False

    granted = api(
        "POST",
        "/api/access/delegate",
        manager_token,
        json={"employee_id": member_id, "action": "attendance.view_department"},
    )
    assert granted.status_code == 200, granted.text
    blocked_delegate = api(
        "POST",
        "/api/access/delegate",
        manager_token,
        json={"employee_id": member_id, "action": "attendance.correct"},
    )
    assert blocked_delegate.status_code == 403

    visible = api("GET", f"/api/attendance/calendar?employee_id={manager_id}&month=2026-12", member_token)
    assert visible.status_code == 200, visible.text
    cannot_correct = api(
        "POST",
        "/api/attendance/corrections",
        member_token,
        json={"employee_id": manager_id, "shift_date": "2026-12-01", "status": "Absent"},
    )
    assert cannot_correct.status_code == 403
    other_department = api("GET", "/api/attendance/calendar?employee_id=" + str(manager_id) + "&month=2026-12", tokens["usman"])
    assert other_department.status_code == 403
    salary = api("GET", f"/api/salary?employee_id={member_id}", manager_token)
    assert salary.status_code == 403

    preview = api("GET", f"/api/announcements/preview?audience=Team&team_id={department_id}", manager_token)
    assert preview.status_code == 200, preview.text
    assert preview.json()["count"] == 2
    assert "Dispatch" in preview.json()["label"]
    published = api(
        "POST",
        "/api/announcements",
        manager_token,
        json={
            "title": "Dispatch briefing",
            "body": "One post for the whole department.",
            "audience": "Team",
            "team_id": department_id,
            "client_key": "dispatch-briefing-1",
        },
    )
    again = api(
        "POST",
        "/api/announcements",
        manager_token,
        json={
            "title": "Dispatch briefing",
            "body": "One post for the whole department.",
            "audience": "Team",
            "team_id": department_id,
            "client_key": "dispatch-briefing-1",
        },
    )
    assert published.status_code == 200, published.text
    assert again.json()["id"] == published.json()["id"]
    with sql() as conn:
        count = conn.execute("SELECT count(*) AS n FROM announcements WHERE client_key = 'dispatch-briefing-1'").fetchone()
    assert count["n"] == 1
    assert api("GET", "/api/announcements?search=Dispatch%20briefing", member_token).json()["total"] == 1
    assert api("GET", "/api/announcements?search=Dispatch%20briefing", tokens["usman"]).json()["total"] == 0

    revoked = api(
        "PUT",
        f"/api/employees/{manager_id}/access",
        tokens["ceo"],
        json={"action": "attendance.view_department", "effect": "inherit", "can_delegate": False},
    )
    assert revoked.status_code == 200, revoked.text
    lost = api("GET", f"/api/attendance/calendar?employee_id={manager_id}&month=2026-12", member_token)
    assert lost.status_code == 403

    denied = api(
        "PUT",
        f"/api/employees/{manager_id}/access",
        tokens["ceo"],
        json={"action": "attendance.view_department", "effect": "deny", "can_delegate": False},
    )
    assert denied.status_code == 200
    assert api("GET", f"/api/attendance/calendar?employee_id={member_id}&month=2026-12", manager_token).status_code == 403
    own = api("GET", f"/api/attendance/calendar?employee_id={manager_id}&month=2026-12", manager_token)
    assert own.status_code == 200

    moved = api("PATCH", f"/api/employees/{member_id}", tokens["ceo"], json={"team_id": SALES, "role": "User"})
    assert moved.status_code == 200, moved.text
    assert api("GET", "/api/announcements?search=Dispatch%20briefing", member_token).json()["total"] == 0

    replaced = api("POST", f"/api/teams/{department_id}/manager", tokens["ceo"], json={"employee_id": member_id})
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["department"]["manager_name"] == "Imran Shah"
    former = next(row for row in replaced.json()["members"] if row["id"] == manager_id)
    assert former["role"] == "User"

    mine = api("GET", "/api/attendance/mine", tokens["ceo"])
    other = api("GET", f"/api/attendance/calendar?employee_id={FATIMA}&month=2026-12", tokens["ceo"])
    assert mine.status_code == 200
    assert other.status_code == 200
    assert other.json()["employee_id"] == FATIMA
    assert other.json()["shift"] == "Night"
    assert mine.json()["shift"] == "Morning"
    profile = api("GET", "/api/me", tokens["ceo"])
    assert "_grants" not in profile.json()
    assert profile.json()["capabilities"]["departments"] is True
    assert "Server-Timing" in profile.headers


def test_support_already_has_one_manager(api, tokens):
    departments = api("GET", "/api/teams", tokens["ceo"])
    support = next(row for row in departments.json()["items"] if row["name"] == "Support")
    assert support["manager_name"] == "Sara Malik"
    assert support["member_count"] >= 3
