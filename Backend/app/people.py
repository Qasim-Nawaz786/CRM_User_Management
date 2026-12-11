import logging
import uuid

from psycopg.errors import UniqueViolation

from app.audit import write_audit
from app.errors import AppError
from app.files import authorize_file, discard_replaced, issue_url, store_new_file
from app.access import revoke_relationship_grants
from app.permissions import assert_employee_visible, can_view_salary, require
from app.query import EMPLOYEE_COLUMNS, as_uuid, get_employee, get_employee_by_slug, like, page_window, paged
from app.slugs import next_slug, normalize_slug
from app.storage import get_storage, stored_url

logger = logging.getLogger("westcrew")


def list_teams(conn, actor: dict) -> dict:
    require(actor, "teams.list")
    if actor["role"] == "CEO":
        rows = conn.execute(
            """
            SELECT t.id, t.name, t.manager_id, m.name AS manager_name,
                   (SELECT count(*) FROM employees e WHERE e.team_id = t.id AND e.status = 'Active') AS member_count
            FROM teams t
            LEFT JOIN employees m ON m.id = t.manager_id
            ORDER BY t.name
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT t.id, t.name, t.manager_id, m.name AS manager_name,
                   (SELECT count(*) FROM employees e WHERE e.team_id = t.id AND e.status = 'Active') AS member_count
            FROM teams t
            LEFT JOIN employees m ON m.id = t.manager_id
            WHERE t.id = %s
            """,
            (str(actor["team_id"]),),
        ).fetchall()
    return {"items": list(rows)}


def create_team(conn, actor: dict, name: str) -> dict:
    require(actor, "teams.create")
    team_id = str(uuid.uuid4())
    try:
        conn.execute(
            "INSERT INTO teams (id, name) VALUES (%s, %s)",
            (team_id, name.strip()),
        )
    except UniqueViolation:
        raise AppError(409, "A team with this name already exists.") from None
    return conn.execute(
        "SELECT id, name, manager_id FROM teams WHERE id = %s",
        (team_id,),
    ).fetchone()


def list_employees(conn, actor, *, search, role, team_id, status, page, page_size, sort):
    require(actor, "employees.list")
    page, page_size, offset = page_window(page, page_size)
    where, args = _employee_filters(actor, search, role, team_id, status, conn)
    order = {"name": "e.name", "joining_date": "e.joining_date", "role": "e.role"}.get(sort or "name", "e.name")
    count_sql = f"SELECT count(*) AS n FROM employees e WHERE {where}"
    data_sql = f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE {where}
        ORDER BY {order}, e.name
        LIMIT %s OFFSET %s
    """
    return paged(conn, count_sql, args, data_sql, [*args, page_size, offset], page, page_size)


def visible_employee(conn, actor, employee_id: str):
    employee = get_employee(conn, as_uuid(employee_id))
    if employee is None:
        raise AppError(404, "We could not find that employee.")
    assert_employee_visible(actor, employee, conn)
    return employee


def visible_employee_by_slug(conn, actor, slug: str):
    normalized = normalize_slug(slug)
    if normalized is None:
        raise AppError(404, "We could not find that employee.")
    employee = get_employee_by_slug(conn, normalized)
    if employee is None:
        raise AppError(404, "We could not find that employee.")
    assert_employee_visible(actor, employee, conn)
    return employee


def create_employee(conn, actor, data) -> dict:
    role = data.role
    team_id = str(data.team_id) if data.team_id else None
    if actor["role"] != "CEO":
        from app.access import require_action

        if role != "User" or not actor.get("team_id") or team_id != str(actor["team_id"]):
            raise AppError(403, "You can only invite a user into your own department.")
        require_action(conn, actor, "employees.invite", actor["team_id"])
    else:
        require(actor, "employees.create")
    if role == "CEO":
        team_id = None
    elif not team_id:
        raise AppError(422, "Choose a team.", {"team_id": "Choose a team."})
    else:
        team_id = as_uuid(team_id, "team_id")
        if conn.execute("SELECT 1 FROM teams WHERE id = %s", (team_id,)).fetchone() is None:
            raise AppError(422, "Choose a valid team.", {"team_id": "Choose a valid team."})
    if role == "Manager":
        _assert_manager_slot(conn, team_id, None)
    employee_id = str(uuid.uuid4())
    email = str(data.email).lower()
    name = data.name.strip()
    _insert_employee(
        conn,
        employee_id=employee_id,
        team_id=team_id,
        name=name,
        email=email,
        phone=data.phone.strip(),
        role=role,
        joining_date=data.joining_date,
        shift=data.shift,
    )
    if role == "Manager":
        conn.execute("UPDATE teams SET manager_id = %s WHERE id = %s", (employee_id, team_id))
    write_audit(conn, actor["id"], "role_change", employee_id)
    employee = get_employee(conn, employee_id)
    from app.accounts import deliver_invite

    deliver_invite(conn, employee)
    return dict(employee)


def update_employee(conn, actor, employee_id: str, changes: dict) -> dict:
    target = get_employee(conn, as_uuid(employee_id))
    if target is None:
        raise AppError(404, "We could not find that employee.")
    privileged = {"role", "team_id", "status", "shift", "joining_date", "name"}
    if str(actor["id"]) == str(target["id"]):
        if any(field in changes for field in privileged):
            raise AppError(403, "You cannot change your own role, team, or active status.")
        if "phone" in changes:
            conn.execute(
                "UPDATE employees SET phone = %s, updated_at = now() WHERE id = %s",
                (changes["phone"].strip(), str(target["id"])),
            )
        return get_employee(conn, target["id"])
    if actor["role"] != "CEO":
        return _update_department_fields(conn, actor, target, changes)
    require(actor, "employees.update_privileged")
    assert_employee_visible(actor, target, conn)
    new_role = changes.get("role", target["role"])
    new_status = changes.get("status", target["status"])
    new_team = changes["team_id"] if "team_id" in changes else target["team_id"]
    _assert_not_last_ceo(conn, target, new_role, new_status)
    if new_role == "CEO":
        new_team = None
    elif new_role == "User" and new_team is None:
        new_team = None
    elif new_team is None:
        raise AppError(422, "Choose a department.", {"team_id": "Choose a department."})
    else:
        new_team = as_uuid(new_team, "team_id")
        if conn.execute("SELECT 1 FROM teams WHERE id = %s", (new_team,)).fetchone() is None:
            raise AppError(422, "Choose a valid team.", {"team_id": "Choose a valid team."})
    if new_role == "Manager" and new_status == "Active":
        _assert_manager_slot(conn, new_team, target["id"])
    changed_access = (
        new_role != target["role"]
        or str(new_team) != str(target["team_id"])
        or new_status != target["status"]
    )
    try:
        conn.execute(
            """
            UPDATE employees
            SET name = %s, phone = %s, role = %s, team_id = %s, joining_date = %s,
                shift = %s, status = %s, updated_at = now()
            WHERE id = %s
            """,
            (
                changes.get("name", target["name"]).strip(),
                changes.get("phone", target["phone"]).strip(),
                new_role,
                new_team,
                changes.get("joining_date", target["joining_date"]),
                changes.get("shift", target["shift"]),
                new_status,
                str(target["id"]),
            ),
        )
    except UniqueViolation:
        raise AppError(409, "This team already has a manager. Change the current manager first.") from None
    if new_status != "Active":
        from app.accounts import revoke_sessions

        revoke_sessions(conn, target["id"])
    if target["role"] == "Manager" and (new_role != "Manager" or str(new_team) != str(target["team_id"]) or new_status != "Active"):
        conn.execute(
            "UPDATE teams SET manager_id = NULL WHERE manager_id = %s AND id = %s",
            (str(target["id"]), str(target["team_id"])),
        )
    if new_role == "Manager" and new_status == "Active":
        conn.execute("UPDATE teams SET manager_id = %s WHERE id = %s", (str(target["id"]), new_team))
    if changed_access:
        write_audit(conn, actor["id"], "role_change", target["id"], subject_id=target["id"], department_id=new_team)
        revoke_relationship_grants(conn, target["id"], actor["id"])
    return get_employee(conn, target["id"])


def save_photo(conn, actor, employee_id: str, data: bytes, original_name: str, created_keys: list) -> dict:
    employee = get_employee(conn, as_uuid(employee_id))
    if employee is None:
        raise AppError(404, "We could not find that employee.")
    if not (actor["role"] == "CEO" or str(actor["id"]) == str(employee["id"])):
        raise AppError(403, "You can only change your own photo.")
    storage = get_storage()
    file_id, key = store_new_file(
        conn,
        storage,
        kind="photo",
        owner_id=str(employee["id"]),
        data=data,
        original_name=original_name,
        actor_id=str(actor["id"]),
    )
    created_keys.append(key)
    old_key = None
    old_id = employee["photo_file_id"]
    if old_id:
        old = conn.execute("SELECT object_key FROM files WHERE id = %s", (str(old_id),)).fetchone()
        old_key = old["object_key"] if old else None
        conn.execute("UPDATE employees SET photo_file_id = NULL WHERE id = %s", (str(employee["id"]),))
        if old:
            conn.execute("DELETE FROM files WHERE id = %s", (str(old_id),))
    conn.execute(
        "UPDATE employees SET photo_file_id = %s, photo_url = %s, updated_at = now() WHERE id = %s",
        (file_id, stored_url(key), str(employee["id"])),
    )
    return {"file_id": file_id, "old_key": old_key, "old_file_id": old_id}


def finish_replace(old_key, old_file_id) -> None:
    discard_replaced(get_storage(), old_key, old_file_id)


def photo_url(conn, actor, employee_id: str) -> dict:
    employee = visible_employee(conn, actor, employee_id)
    if not employee["photo_file_id"]:
        raise AppError(404, "This employee does not have a photo.")
    return issue_url(conn, actor, str(employee["photo_file_id"]))


def read_local_file(conn, file_id: str, employee_id: str, exp: str, signature: str):
    from app.storage import verify_download

    if not verify_download(file_id, employee_id, exp, signature):
        raise AppError(403, "This download link has expired.")
    actor = get_employee(conn, as_uuid(employee_id, "eid"))
    if actor is None or actor["status"] != "Active":
        raise AppError(403, "This account is inactive.")
    file_row = authorize_file(conn, actor, file_id)
    storage = get_storage()
    if not hasattr(storage, "read"):
        raise AppError(404, "This file is not available through the app server.")
    return file_row, storage.read(file_row["object_key"])


def _employee_filters(actor, search, role, team_id, status, conn=None):
    from app.access import scope_for

    where = ["TRUE"]
    args: list = []
    scope = "all" if conn is None and actor["role"] == "CEO" else scope_for(conn, actor, "employees.view_department") if conn else ("department" if actor["role"] == "Manager" else "self" if actor["role"] == "User" else "all")
    if scope == "department":
        where.append("e.team_id = %s")
        args.append(str(actor["team_id"]))
        if team_id and as_uuid(team_id, "team_id") != str(actor["team_id"]):
            raise AppError(403, "You can only view your own department.")
    elif scope == "self":
        where.append("e.id = %s")
        args.append(str(actor["id"]))
    elif team_id:
        where.append("e.team_id = %s")
        args.append(as_uuid(team_id, "team_id"))
    if role:
        if role not in {"CEO", "Manager", "User"}:
            raise AppError(422, "Choose a valid role.", {"role": "Choose CEO, Manager, or User."})
        where.append("e.role = %s")
        args.append(role)
    if status:
        if status not in {"Active", "Inactive"}:
            raise AppError(422, "Choose a valid status.", {"status": "Choose Active or Inactive."})
        where.append("e.status = %s")
        args.append(status)
    if search:
        pattern = like(search)
        where.append("(e.name ILIKE %s ESCAPE '\\' OR e.email ILIKE %s ESCAPE '\\' OR e.phone ILIKE %s ESCAPE '\\')")
        args.extend([pattern, pattern, pattern])
    return " AND ".join(where), args


def department_detail(conn, actor, team_id: str) -> dict:
    if actor["role"] != "CEO":
        raise AppError(403, "Only the CEO can manage departments.")
    team = conn.execute(
        """
        SELECT t.id, t.name, t.manager_id, m.name AS manager_name,
               (SELECT count(*) FROM employees e WHERE e.team_id = t.id AND e.status = 'Active') AS member_count
        FROM teams t
        LEFT JOIN employees m ON m.id = t.manager_id
        WHERE t.id = %s
        """,
        (as_uuid(team_id, "team_id"),),
    ).fetchone()
    if team is None:
        raise AppError(404, "We could not find that department.")
    members = conn.execute(
        f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE e.team_id = %s
        ORDER BY e.role, e.name
        """,
        (str(team["id"]),),
    ).fetchall()
    return {"department": dict(team), "members": list(members)}


def appoint_manager(conn, actor, team_id: str, employee_id: str) -> dict:
    if actor["role"] != "CEO":
        raise AppError(403, "Only the CEO can appoint a department manager.")
    team = department_detail(conn, actor, team_id)["department"]
    employee = get_employee(conn, as_uuid(employee_id, "employee_id"))
    if employee is None or employee["status"] != "Active":
        raise AppError(422, "Choose an active employee.", {"employee_id": "Choose an active employee."})
    if team["manager_id"] and str(team["manager_id"]) != str(employee["id"]):
        update_employee(conn, actor, team["manager_id"], {"role": "User"})
    if str(employee["team_id"]) != str(team["id"]):
        update_employee(conn, actor, employee["id"], {"team_id": str(team["id"]), "role": "User"})
    update_employee(conn, actor, employee["id"], {"role": "Manager", "team_id": str(team["id"])})
    return department_detail(conn, actor, team["id"])


def _assert_not_last_ceo(conn, target, new_role, new_status) -> None:
    if target["role"] != "CEO" or target["status"] != "Active":
        return
    if new_role == "CEO" and new_status == "Active":
        return
    remaining = conn.execute(
        "SELECT count(*) AS n FROM employees WHERE role = 'CEO' AND status = 'Active' AND id <> %s",
        (str(target["id"]),),
    ).fetchone()["n"]
    if remaining < 1:
        raise AppError(409, "The company needs at least one active CEO.")


def _update_department_fields(conn, actor, target, changes: dict) -> dict:
    from app.access import require_action

    if set(changes) - {"name", "phone", "team_id"}:
        raise AppError(403, "You cannot change role, shift, or active status.")
    if target["role"] == "CEO":
        raise AppError(403, "You cannot change the CEO.")
    new_name = changes.get("name", target["name"])
    new_phone = changes.get("phone", target["phone"])
    if "name" in changes and changes["name"].strip() != target["name"]:
        require_action(conn, actor, "employees.edit_name", target.get("team_id"))
        if str(target.get("team_id")) != str(actor.get("team_id")):
            raise AppError(403, "You can only edit people in your own department.")
    if "phone" in changes and changes["phone"].strip() != target["phone"]:
        require_action(conn, actor, "employees.edit_contact", target.get("team_id"))
        if str(target.get("team_id")) != str(actor.get("team_id")):
            raise AppError(403, "You can only edit people in your own department.")
    new_role = target["role"]
    new_team = target["team_id"]
    team_changed = "team_id" in changes and str(changes.get("team_id") or "") != str(target.get("team_id") or "")
    if team_changed:
        if not changes.get("team_id"):
            require_action(conn, actor, "employees.remove_department", target.get("team_id"))
            if str(target.get("team_id")) != str(actor.get("team_id")):
                raise AppError(403, "You can only remove members of your own department.")
            new_role = "User"
            new_team = None
        else:
            new_team = as_uuid(changes["team_id"], "team_id")
            if new_team != str(actor.get("team_id")):
                raise AppError(403, "You can only add someone to your own department.")
            require_action(conn, actor, "employees.assign", actor.get("team_id"))
            new_role = "User"
    try:
        conn.execute(
            """
            UPDATE employees
            SET name = %s, phone = %s, role = %s, team_id = %s, updated_at = now()
            WHERE id = %s
            """,
            (new_name.strip(), new_phone.strip(), new_role, new_team, str(target["id"])),
        )
    except UniqueViolation:
        raise AppError(409, "This department already has a manager. Change the current manager first.") from None
    if target["role"] == "Manager" and (new_role != "Manager" or str(new_team) != str(target["team_id"])):
        conn.execute(
            "UPDATE teams SET manager_id = NULL WHERE manager_id = %s",
            (str(target["id"]),),
        )
    if team_changed or new_role != target["role"]:
        write_audit(conn, actor["id"], "role_change", target["id"], subject_id=target["id"], department_id=new_team)
        revoke_relationship_grants(conn, target["id"], actor["id"])
    return get_employee(conn, target["id"])


def _assert_manager_slot(conn, team_id, current_id) -> None:
    row = conn.execute(
        """
        SELECT id FROM employees
        WHERE team_id = %s AND role = 'Manager' AND status = 'Active' AND id <> %s
        """,
        (str(team_id), str(current_id) if current_id else "00000000-0000-0000-0000-000000000000"),
    ).fetchone()
    if row:
        raise AppError(409, "This team already has a manager. Change the current manager first.")


def _constraint_name(exc: UniqueViolation) -> str:
    diag = getattr(exc, "diag", None)
    return getattr(diag, "constraint_name", "") or ""


def _insert_employee(conn, *, employee_id, team_id, name, email, phone, role, joining_date, shift) -> None:
    """Insert one employee, retrying when a concurrent create takes the same slug."""
    slug = next_slug(conn, name)
    for _ in range(8):
        try:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO employees
                        (id, team_id, name, email, phone, role, joining_date, shift, status, slug)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Active', %s)
                    """,
                    (employee_id, team_id, name, email, phone, role, joining_date, shift, slug),
                )
            return
        except UniqueViolation as exc:
            if _constraint_name(exc) != "employees_slug_unique":
                raise AppError(409, "An employee with this email already exists.") from None
            slug = next_slug(conn, name)
    raise AppError(409, "A profile address could not be reserved. Try again.")


def assign_by_email(conn, actor, email: str) -> dict:
    from app.access import require_action

    if not actor.get("team_id"):
        raise AppError(403, "You can only add someone to your own department.")
    require_action(conn, actor, "employees.assign", actor["team_id"])
    target = conn.execute(
        f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE lower(e.email) = lower(%s)
        """,
        (email.strip(),),
    ).fetchone()
    if target is None or target["status"] != "Active" or target["role"] == "CEO":
        raise AppError(404, "We could not find an eligible employee with that email.")
    if str(target["team_id"]) == str(actor["team_id"]):
        return get_employee(conn, target["id"])
    return _update_department_fields(conn, actor, target, {"team_id": str(actor["team_id"])})


def salary_allowed(actor, employee_id) -> bool:
    return can_view_salary(actor, employee_id)
