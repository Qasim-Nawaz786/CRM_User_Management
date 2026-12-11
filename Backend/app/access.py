"""Effective permissions: role defaults, CEO decisions, and manager grants."""

import time
import uuid

from psycopg.errors import UniqueViolation

from app.audit import write_audit
from app.errors import AppError
from app.query import as_uuid
from app.timing import add

# Actions a CEO may grant, deny, or let a manager delegate. Salary, company
# announcements, and permission administration stay with the CEO.
ACTIONS = {
    "employees.view_department": {"label": "View employee profiles", "module": "People", "scope": "This department", "manager": True, "delegable": True},
    "employees.invite": {"label": "Invite a new employee", "module": "People", "scope": "This department", "manager": False, "delegable": True},
    "employees.assign": {"label": "Add an existing employee", "module": "People", "scope": "This department", "manager": False, "delegable": True},
    "employees.edit_name": {"label": "Edit employee name", "module": "People", "scope": "This department", "manager": False, "delegable": True},
    "employees.edit_contact": {"label": "Edit contact details", "module": "People", "scope": "This department", "manager": False, "delegable": True},
    "employees.remove_department": {"label": "Remove from department", "module": "People", "scope": "This department", "manager": False, "delegable": True},
    "attendance.view_department": {"label": "View attendance", "module": "Attendance", "scope": "This department", "manager": True, "delegable": True},
    "attendance.correct": {"label": "Correct attendance", "module": "Attendance", "scope": "This department", "manager": True, "delegable": True},
    "leave.view_department": {"label": "View leave requests", "module": "Leave", "scope": "This department", "manager": True, "delegable": True},
    "leave.approve": {"label": "Approve leave", "module": "Leave", "scope": "This department", "manager": True, "delegable": True},
    "tasks.view_department": {"label": "View tasks", "module": "Tasks", "scope": "This department", "manager": True, "delegable": True},
    "tasks.assign": {"label": "Assign tasks", "module": "Tasks", "scope": "This department", "manager": True, "delegable": True},
    "interviews.view": {"label": "View interviews", "module": "Interviews", "scope": "This department", "manager": True, "delegable": True},
    "interviews.manage": {"label": "Change interviews", "module": "Interviews", "scope": "This department", "manager": True, "delegable": True},
    "interviews.view_cv": {"label": "Download candidate CVs", "module": "Interviews", "scope": "This department", "manager": True, "delegable": True},
    "performance.view_department": {"label": "View performance", "module": "Performance", "scope": "This department", "manager": True, "delegable": True},
    "performance.rate": {"label": "Rate performance", "module": "Performance", "scope": "This department", "manager": True, "delegable": True},
    "announcements.read_department": {"label": "Read department announcements", "module": "Announcements", "scope": "This department", "manager": True, "delegable": True},
    "announcements.publish_department": {"label": "Publish to the department", "module": "Announcements", "scope": "This department", "manager": True, "delegable": True},
}


def attach_grants(conn, actor: dict) -> dict:
    actor = dict(actor)
    actor["_grants"] = list(
        conn.execute(
            """
            SELECT id, action, effect, source, department_id, can_delegate, granted_by
            FROM access_grants
            WHERE employee_id = %s AND active
            """,
            (str(actor["id"]),),
        ).fetchall()
    )
    return actor


def explain(conn, actor: dict, action: str, department_id=None) -> dict:
    started = time.perf_counter()
    try:
        return _explain(conn, actor, action, department_id)
    finally:
        add("perm", (time.perf_counter() - started) * 1000)


def _explain(conn, actor: dict, action: str, department_id) -> dict:
    if actor["role"] == "CEO":
        return {"allowed": True, "source": "role", "can_delegate": False, "department_id": department_id}
    if action not in ACTIONS:
        return {"allowed": False, "source": None, "can_delegate": False, "department_id": department_id}
    department = str(department_id or actor.get("team_id") or "")
    grants = actor.get("_grants")
    if grants is None:
        grants = attach_grants(conn, actor)["_grants"]
        actor["_grants"] = grants
    for grant in grants:
        if grant["action"] == action and grant["source"] == "ceo" and grant["effect"] == "deny":
            if grant["department_id"] is None or str(grant["department_id"]) == department:
                return {"allowed": False, "source": "ceo", "can_delegate": False, "department_id": department or None}
    for grant in grants:
        if grant["action"] == action and grant["source"] == "ceo" and grant["effect"] == "allow":
            if grant["department_id"] is None or str(grant["department_id"]) == department:
                return {
                    "allowed": True,
                    "source": "ceo",
                    "can_delegate": bool(grant["can_delegate"]) and actor["role"] == "Manager",
                    "department_id": department or None,
                }
    if (
        actor["role"] == "Manager"
        and ACTIONS[action]["manager"]
        and actor.get("team_id")
        and department == str(actor["team_id"])
    ):
        return {"allowed": True, "source": "role", "can_delegate": False, "department_id": department}
    for grant in grants:
        if grant["source"] != "manager" or grant["effect"] != "allow" or grant["action"] != action:
            continue
        if not actor.get("team_id") or str(grant["department_id"]) != str(actor["team_id"]):
            continue
        if _granter_can_delegate(conn, grant["granted_by"], action, grant["department_id"]):
            return {"allowed": True, "source": "manager", "can_delegate": False, "department_id": str(grant["department_id"])}
    return {"allowed": False, "source": None, "can_delegate": False, "department_id": department or None}


def _granter_can_delegate(conn, granter_id, action: str, department_id) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM employees granter
        JOIN teams t ON t.id = granter.team_id AND t.manager_id = granter.id
        JOIN access_grants g ON g.employee_id = granter.id
        WHERE granter.id = %s
          AND granter.status = 'Active'
          AND granter.team_id = %s
          AND g.action = %s
          AND g.source = 'ceo'
          AND g.effect = 'allow'
          AND g.can_delegate
          AND g.active
          AND (g.department_id IS NULL OR g.department_id = granter.team_id)
        """,
        (str(granter_id), str(department_id), action),
    ).fetchone()
    return row is not None


def require_action(conn, actor: dict, action: str, department_id=None) -> None:
    if not explain(conn, actor, action, department_id)["allowed"]:
        raise AppError(403, "You do not have access to this.")


def require_any(conn, actor: dict, actions: list[str], department_id=None) -> None:
    if actor["role"] == "CEO":
        return
    if any(explain(conn, actor, action, department_id)["allowed"] for action in actions):
        return
    raise AppError(403, "You do not have access to this.")


def scope_for(conn, actor: dict, action: str) -> str:
    """all, department, or self."""
    if actor["role"] == "CEO":
        return "all"
    if explain(conn, actor, action, actor.get("team_id"))["allowed"]:
        return "department"
    return "self"


def capabilities(conn, actor: dict) -> dict:
    if actor["role"] == "CEO":
        return {
            "departments": True,
            "people": True,
            "interviews": True,
            "announce": True,
            "delegate": False,
            "company_announce": True,
            "view_attendance": True,
        }
    view_people = explain(conn, actor, "employees.view_department")["allowed"]
    interviews = explain(conn, actor, "interviews.manage")["allowed"]
    announce = explain(conn, actor, "announcements.publish_department")["allowed"]
    view_attendance = explain(conn, actor, "attendance.view_department")["allowed"]
    delegate = any(explain(conn, actor, action)["can_delegate"] for action in ACTIONS)
    return {
        "departments": False,
        "people": view_people,
        "interviews": interviews or explain(conn, actor, "interviews.view")["allowed"],
        "announce": announce,
        "delegate": delegate,
        "company_announce": False,
        "view_attendance": view_attendance,
        "edit_name": explain(conn, actor, "employees.edit_name")["allowed"],
        "edit_contact": explain(conn, actor, "employees.edit_contact")["allowed"],
        "invite": explain(conn, actor, "employees.invite")["allowed"],
        "assign": explain(conn, actor, "employees.assign")["allowed"],
        "remove_member": explain(conn, actor, "employees.remove_department")["allowed"],
    }


def permission_rows(conn, actor: dict, employee: dict) -> list[dict]:
    if actor["role"] != "CEO" and str(actor["id"]) != str(employee["id"]):
        if not explain(conn, actor, "employees.view_department", employee.get("team_id"))["allowed"]:
            raise AppError(403, "You do not have access to this employee.")
    snapshot = attach_grants(conn, employee)
    grants = snapshot.get("_grants") or []
    rows = []
    for action, meta in ACTIONS.items():
        decision = _explain(conn, snapshot, action, employee.get("team_id"))
        ceo_grant = next(
            (grant for grant in grants if grant["action"] == action and grant["source"] == "ceo"),
            None,
        )
        rows.append(
            {
                "action": action,
                "label": meta["label"],
                "module": meta["module"],
                "scope": meta["scope"],
                "allowed": decision["allowed"],
                "source": decision["source"] or "none",
                "effect": "inherit" if ceo_grant is None else ceo_grant["effect"],
                "manager_default": meta["manager"],
                "can_delegate": decision["can_delegate"],
                "delegable": meta["delegable"],
                "department_id": None if employee.get("team_id") is None else str(employee["team_id"]),
                "department_name": employee.get("team_name"),
            }
        )
    return rows


def set_ceo_access(conn, actor: dict, employee: dict, action: str, effect: str, can_delegate: bool) -> dict:
    if actor["role"] != "CEO":
        raise AppError(403, "Only the CEO can change access.")
    if action not in ACTIONS:
        raise AppError(422, "Choose a valid action.", {"action": "Choose a valid action."})
    if str(actor["id"]) == str(employee["id"]):
        raise AppError(403, "You cannot change your own access.")
    department_id = None if employee["team_id"] is None else str(employee["team_id"])
    conn.execute(
        """
        UPDATE access_grants
        SET active = false, revoked_at = now(), revoked_by = %s
        WHERE employee_id = %s AND action = %s AND source = 'ceo' AND active
        """,
        (str(actor["id"]), str(employee["id"]), action),
    )
    if effect == "inherit":
        if not can_delegate:
            _revoke_issued(conn, employee["id"], action, actor["id"])
        write_audit(
            conn,
            actor["id"],
            "access_revoke",
            employee["id"],
            subject_id=employee["id"],
            department_id=department_id,
            detail=action,
        )
        return {"saved": True}
    if effect not in {"allow", "deny"}:
        raise AppError(422, "Choose allow, deny, or inherit.", {"effect": "Choose allow, deny, or inherit."})
    delegate = bool(can_delegate) and effect == "allow" and employee["role"] == "Manager" and ACTIONS[action]["delegable"]
    try:
        conn.execute(
            """
            INSERT INTO access_grants
                (id, employee_id, action, effect, source, department_id, can_delegate, granted_by)
            VALUES (%s, %s, %s, %s, 'ceo', %s, %s, %s)
            """,
            (str(uuid.uuid4()), str(employee["id"]), action, effect, department_id, delegate, str(actor["id"])),
        )
    except UniqueViolation:
        raise AppError(409, "That access change was already saved.") from None
    if effect == "deny" or not delegate:
        _revoke_issued(conn, employee["id"], action, actor["id"])
    write_audit(
        conn,
        actor["id"],
        "access_grant" if effect == "allow" else "access_deny",
        employee["id"],
        subject_id=employee["id"],
        department_id=department_id,
        detail=f"{action} delegate={str(delegate).lower()}",
    )
    return {"saved": True}


def delegate_action(conn, actor: dict, employee: dict, action: str) -> dict:
    if action not in ACTIONS:
        raise AppError(422, "Choose a valid action.", {"action": "Choose a valid action."})
    decision = explain(conn, actor, action, actor.get("team_id"))
    if not decision["can_delegate"]:
        raise AppError(403, "You cannot delegate this action.")
    if str(employee["id"]) == str(actor["id"]):
        raise AppError(403, "You cannot change your own access.")
    if employee["status"] != "Active" or str(employee.get("team_id")) != str(actor.get("team_id")):
        raise AppError(403, "You can only delegate to an active member of your department.")
    conn.execute(
        """
        UPDATE access_grants
        SET active = false, revoked_at = now(), revoked_by = %s
        WHERE employee_id = %s AND action = %s AND source = 'manager' AND department_id = %s AND active
        """,
        (str(actor["id"]), str(employee["id"]), action, str(actor["team_id"])),
    )
    conn.execute(
        """
        INSERT INTO access_grants
            (id, employee_id, action, effect, source, department_id, can_delegate, granted_by)
        VALUES (%s, %s, %s, 'allow', 'manager', %s, false, %s)
        """,
        (str(uuid.uuid4()), str(employee["id"]), action, str(actor["team_id"]), str(actor["id"])),
    )
    write_audit(
        conn,
        actor["id"],
        "access_grant",
        employee["id"],
        subject_id=employee["id"],
        department_id=actor["team_id"],
        detail=action,
    )
    return {"saved": True}


def revoke_relationship_grants(conn, employee_id, actor_id) -> None:
    rows = conn.execute(
        """
        UPDATE access_grants
        SET active = false, revoked_at = now(), revoked_by = %s
        WHERE active AND (granted_by = %s OR (employee_id = %s AND source = 'manager'))
        RETURNING id, employee_id, action, department_id
        """,
        (str(actor_id), str(employee_id), str(employee_id)),
    ).fetchall()
    for row in rows:
        write_audit(
            conn,
            actor_id,
            "access_revoke",
            row["employee_id"],
            subject_id=row["employee_id"],
            department_id=row["department_id"],
            detail=row["action"],
        )


def save_access_batch(conn, actor: dict, employee: dict, *, role: str | None, team_id: str | None, clear_department: bool, grants: list) -> dict:
    from app.people import update_employee
    from app.query import get_employee

    if actor["role"] != "CEO":
        raise AppError(403, "Only the CEO can change access.")
    next_role = role or employee["role"]
    changes = {}
    if next_role == "CEO":
        if employee["role"] != "CEO" or employee.get("team_id") is not None:
            changes = {"role": "CEO", "team_id": None}
    elif clear_department:
        if next_role == "Manager":
            raise AppError(422, "Choose a department for this manager.", {"team_id": "Choose a department."})
        changes = {"role": "User", "team_id": None}
    else:
        if next_role == "Manager" and not team_id and not employee.get("team_id"):
            raise AppError(422, "Choose a department for this manager.", {"team_id": "Choose a department."})
        chosen = team_id or (None if employee.get("team_id") is None else str(employee["team_id"]))
        if next_role == "Manager" and chosen:
            current = conn.execute("SELECT manager_id FROM teams WHERE id = %s", (str(chosen),)).fetchone()
            if current and current["manager_id"] and str(current["manager_id"]) != str(employee["id"]):
                update_employee(conn, actor, current["manager_id"], {"role": "User"})
        if role and role != employee["role"]:
            changes["role"] = role
        if team_id is not None and str(team_id) != str(employee.get("team_id") or ""):
            changes["team_id"] = team_id
            changes.setdefault("role", next_role)
    if changes:
        employee = update_employee(conn, actor, employee["id"], changes)
    for grant in grants:
        set_ceo_access(conn, actor, employee, grant.action, grant.effect, grant.can_delegate)
    employee = get_employee(conn, employee["id"])
    return {"employee": employee, "items": permission_rows(conn, actor, employee)}


def _revoke_issued(conn, manager_id, action: str, actor_id) -> None:
    rows = conn.execute(
        """
        UPDATE access_grants
        SET active = false, revoked_at = now(), revoked_by = %s
        WHERE active AND source = 'manager' AND granted_by = %s AND action = %s
        RETURNING employee_id, action, department_id
        """,
        (str(actor_id), str(manager_id), action),
    ).fetchall()
    for row in rows:
        write_audit(
            conn,
            actor_id,
            "access_revoke",
            row["employee_id"],
            subject_id=row["employee_id"],
            department_id=row["department_id"],
            detail=row["action"],
        )
