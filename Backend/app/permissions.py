from app.errors import AppError

# Role gate for each module action. Record-level checks are applied after this.
MATRIX = {
    "teams.create": {"CEO"},
    "teams.list": {"CEO", "Manager", "User"},
    "employees.create": {"CEO"},
    "employees.list": {"CEO", "Manager", "User"},
    "employees.update_privileged": {"CEO"},
    "settings.update": {"CEO"},
    "attendance.check": {"CEO", "Manager", "User"},
    "attendance.correct": {"CEO", "Manager"},
    "leave.create": {"CEO", "Manager", "User"},
    "leave.review": {"CEO", "Manager"},
    "candidates.manage": {"CEO", "Manager"},
    "tasks.create": {"CEO", "Manager"},
    "tasks.update_status": {"CEO", "Manager", "User"},
    "performance.rate": {"CEO", "Manager"},
    "performance.read": {"CEO", "Manager", "User"},
    "salary.write": {"CEO"},
    "salary.read": {"CEO", "Manager", "User"},
    "announcements.publish_company": {"CEO"},
    "announcements.publish_team": {"CEO", "Manager"},
    "announcements.read": {"CEO", "Manager", "User"},
    "dashboard.read": {"CEO", "Manager", "User"},
}


DELEGATED = {
    "attendance.correct": "attendance.correct",
    "leave.review": "leave.approve",
    "candidates.manage": "interviews.manage",
    "tasks.create": "tasks.assign",
    "announcements.publish_team": "announcements.publish_department",
    "performance.rate": "performance.rate",
}


def require(actor: dict, action: str, conn=None, department_id=None) -> None:
    if actor["role"] == "CEO":
        return
    mapped = DELEGATED.get(action)
    if mapped and conn is not None:
        from app.access import require_action

        require_action(conn, actor, mapped, department_id or actor.get("team_id"))
        return
    allowed = MATRIX.get(action, set())
    if actor["role"] not in allowed:
        raise AppError(403, "You do not have access to this.")


def same_person(actor: dict, employee_id) -> bool:
    return str(actor["id"]) == str(employee_id)


def can_view_employee(actor: dict, employee: dict, conn=None) -> bool:
    if actor["role"] == "CEO" or same_person(actor, employee["id"]):
        return True
    if conn is None or employee.get("team_id") is None:
        return actor["role"] == "Manager" and str(employee.get("team_id")) == str(actor.get("team_id"))
    from app.access import explain

    return explain(conn, actor, "employees.view_department", employee["team_id"])["allowed"]


def can_view_salary(actor: dict, employee_id) -> bool:
    if actor["role"] == "CEO":
        return True
    return same_person(actor, employee_id)


def can_manage_candidate(actor: dict, candidate: dict, conn=None) -> bool:
    if actor["role"] == "CEO":
        return True
    if conn is None:
        return actor["role"] == "Manager" and str(candidate["team_id"]) == str(actor.get("team_id"))
    from app.access import explain

    return explain(conn, actor, "interviews.manage", candidate.get("team_id"))["allowed"]


def can_view_cv(actor: dict, candidate: dict, conn) -> bool:
    if actor["role"] == "CEO":
        return True
    from app.access import explain

    return explain(conn, actor, "interviews.view_cv", candidate.get("team_id"))["allowed"]


def can_review_leave(actor: dict, employee: dict, conn=None) -> bool:
    if same_person(actor, employee["id"]):
        return False
    if actor["role"] == "CEO":
        return True
    if conn is None:
        return actor["role"] == "Manager" and str(employee.get("team_id")) == str(actor.get("team_id"))
    from app.access import explain

    return explain(conn, actor, "leave.approve", employee.get("team_id"))["allowed"]


def can_assign_to(actor: dict, assignee: dict, conn=None) -> bool:
    if assignee["status"] != "Active":
        return False
    if actor["role"] == "CEO":
        return True
    if conn is None:
        return actor["role"] == "Manager" and str(assignee.get("team_id")) == str(actor.get("team_id"))
    from app.access import explain

    return explain(conn, actor, "tasks.assign", assignee.get("team_id"))["allowed"]


def assert_employee_visible(actor: dict, employee: dict, conn=None) -> None:
    if not can_view_employee(actor, employee, conn):
        raise AppError(403, "You do not have access to this employee.")


def assert_salary_visible(actor: dict, employee_id) -> None:
    if not can_view_salary(actor, employee_id):
        raise AppError(403, "You can only view your own salary.")


def assert_candidate_visible(actor: dict, candidate: dict, conn=None) -> None:
    if not can_manage_candidate(actor, candidate, conn):
        raise AppError(403, "You do not have access to this candidate.")
