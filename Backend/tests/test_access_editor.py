"""Role editor, separate People actions, and the CEO company summary."""

from app.demo_ids import CEO, SALES, USMAN
from app.operations import attention_sentence
from tests.conftest import link_login


def _person(name, email, team_id):
    return {
        "name": name,
        "email": email,
        "phone": "+92 300 5550100",
        "role": "User",
        "team_id": team_id,
        "joining_date": "2026-01-02",
        "shift": "Morning",
    }


def test_attention_sentence_is_quiet_when_nothing_is_waiting():
    assert attention_sentence(0, 0, 0) == "Nothing needs your attention right now."
    assert "1 overdue task." in attention_sentence(1, 0, 0)


def test_the_last_active_ceo_cannot_be_removed(api, tokens, sql):
    from app.errors import AppError
    from app.people import _assert_not_last_ceo

    denied = api("PATCH", f"/api/employees/{CEO}", tokens["ceo"], json={"role": "User", "team_id": SALES})
    assert denied.status_code == 403
    still = api("GET", "/api/me", tokens["ceo"])
    assert still.json()["role"] == "CEO"
    with sql() as conn:
        target = conn.execute("SELECT * FROM employees WHERE id = %s", (CEO,)).fetchone()
        try:
            _assert_not_last_ceo(conn, target, "User", "Active")
        except AppError as error:
            assert error.status == 409
        else:
            raise AssertionError("The last CEO was not protected.")


def test_manager_people_actions_follow_the_saved_switches(api, tokens, sql):
    department = api("POST", "/api/teams", tokens["ceo"], json={"name": "Care"})
    assert department.status_code == 200, department.text
    department_id = department.json()["id"]
    ahmed = api("POST", "/api/employees", tokens["ceo"], json=_person("Ahmed Khan", "ahmed.care@westcrewnetworks.com", department_id))
    member = api("POST", "/api/employees", tokens["ceo"], json=_person("Noor Ali", "noor.care@westcrewnetworks.com", department_id))
    assert ahmed.status_code == 200, ahmed.text
    assert member.status_code == 200, member.text
    ahmed_id = ahmed.json()["id"]
    member_id = member.json()["id"]
    saved = api(
        "PUT",
        f"/api/employees/{ahmed_id}/access/batch",
        tokens["ceo"],
        json={
            "role": "Manager",
            "team_id": department_id,
            "grants": [
                {"action": "employees.view_department", "effect": "allow", "can_delegate": False},
                {"action": "employees.edit_name", "effect": "allow", "can_delegate": False},
                {"action": "employees.invite", "effect": "deny", "can_delegate": False},
                {"action": "employees.remove_department", "effect": "deny", "can_delegate": False},
                {"action": "attendance.view_department", "effect": "allow", "can_delegate": True},
                {"action": "attendance.correct", "effect": "allow", "can_delegate": False},
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    reopened = {row["action"]: row for row in api("GET", f"/api/employees/{ahmed_id}/access", tokens["ceo"]).json()["items"]}
    assert reopened["employees.edit_name"]["allowed"] is True
    assert reopened["employees.edit_name"]["source"] == "ceo"
    assert reopened["employees.invite"]["allowed"] is False
    assert reopened["employees.remove_department"]["allowed"] is False
    assert reopened["attendance.view_department"]["can_delegate"] is True
    assert reopened["attendance.correct"]["can_delegate"] is False

    ahmed_token = link_login(sql, ahmed_id)
    member_token = link_login(sql, member_id)
    renamed = api("PATCH", f"/api/employees/{member_id}", ahmed_token, json={"name": "Noor Ahmed"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Noor Ahmed"
    invite = api("POST", "/api/employees", ahmed_token, json=_person("Extra Person", "extra.care@westcrewnetworks.com", department_id))
    assert invite.status_code == 403
    remove = api("PATCH", f"/api/employees/{member_id}", ahmed_token, json={"team_id": None})
    assert remove.status_code == 403
    other = api("PATCH", f"/api/employees/{USMAN}", ahmed_token, json={"name": "Not Allowed"})
    assert other.status_code == 403
    with sql() as conn:
        unchanged = conn.execute("SELECT name FROM employees WHERE id = %s", (USMAN,)).fetchone()
    assert unchanged["name"] == "Usman Ali"

    turned_off = api(
        "PUT",
        f"/api/employees/{ahmed_id}/access",
        tokens["ceo"],
        json={"action": "employees.edit_name", "effect": "deny", "can_delegate": False},
    )
    assert turned_off.status_code == 200, turned_off.text
    blocked = api("PATCH", f"/api/employees/{member_id}", ahmed_token, json={"name": "Changed Again"})
    assert blocked.status_code == 403
    with sql() as conn:
        kept = conn.execute("SELECT name FROM employees WHERE id = %s", (member_id,)).fetchone()
    assert kept["name"] == "Noor Ahmed"

    delegated = api(
        "POST",
        "/api/access/delegate",
        ahmed_token,
        json={"employee_id": member_id, "action": "attendance.view_department"},
    )
    assert delegated.status_code == 200, delegated.text
    cannot = api(
        "POST",
        "/api/access/delegate",
        ahmed_token,
        json={"employee_id": member_id, "action": "attendance.correct"},
    )
    assert cannot.status_code == 403
    assert api("GET", f"/api/attendance/calendar?employee_id={ahmed_id}&month=2026-12", member_token).status_code == 200
    assert api(
        "POST",
        "/api/attendance/corrections",
        member_token,
        json={"employee_id": ahmed_id, "shift_date": "2026-12-02", "status": "Absent"},
    ).status_code == 403


def test_removing_a_member_keeps_the_account(api, tokens, sql):
    department = api("POST", "/api/teams", tokens["ceo"], json={"name": "Field"})
    person = api("POST", "/api/employees", tokens["ceo"], json=_person("Sana Tariq", "sana.field@westcrewnetworks.com", department.json()["id"]))
    assert person.status_code == 200, person.text
    person_id = person.json()["id"]
    removed = api("PATCH", f"/api/employees/{person_id}", tokens["ceo"], json={"role": "User", "team_id": None})
    assert removed.status_code == 200, removed.text
    assert removed.json()["status"] == "Active"
    assert removed.json()["team_id"] is None
    with sql() as conn:
        row = conn.execute("SELECT id, status FROM employees WHERE id = %s", (person_id,)).fetchone()
    assert row["status"] == "Active"


def test_dashboard_summary_reconciles_with_the_cards(api, tokens):
    dashboard = api("GET", "/api/dashboard", tokens["ceo"])
    assert dashboard.status_code == 200, dashboard.text
    body = dashboard.json()
    cards = {card["key"]: card["count"] for card in body["cards"]}
    listed = api("GET", "/api/employees?status=Active&page_size=1", tokens["ceo"])
    assert cards["active_employees"] == listed.json()["total"]
    assigned = sum(row["active_members"] for row in body["departments"]["items"])
    assert assigned + body["departments"]["unassigned"]["active_members"] == cards["active_employees"]
    assert isinstance(body["company_snapshot"]["text"], str)
    assert body["company_month"]["interviews_label"] == "Interviews scheduled this month"
    assert "attendance_denominator" in body["company_month"]
    manager = api("GET", "/api/dashboard", tokens["bilal"])
    assert manager.json()["company_snapshot"] is None
