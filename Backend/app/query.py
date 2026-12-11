import json
import re
import uuid
from decimal import Decimal

from app.errors import AppError

EMPLOYEE_COLUMNS = """
    e.id, e.slug, e.name, e.email, e.phone, e.role, e.team_id, e.joining_date, e.shift,
    e.status, e.photo_file_id, t.name AS team_name
"""


def page_window(page: int, page_size: int) -> tuple[int, int, int]:
    page = max(1, min(page, 10000))
    page_size = max(1, min(page_size, 100))
    return page, page_size, (page - 1) * page_size


def like(value: str) -> str:
    cleaned = value.strip()[:100]
    cleaned = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{cleaned}%"


def as_uuid(value, field: str = "id") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise AppError(422, "Check the form and try again.", {field: "Enter a valid id."}) from None


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"))


def money_text(value) -> str:
    return format(Decimal(value).quantize(Decimal("0.01")), "f")


def net_salary(base: Decimal, bonus: Decimal, advance: Decimal, deduction: Decimal) -> Decimal:
    amounts = {
        "base_salary": base,
        "bonus": bonus,
        "advance": advance,
        "deduction": deduction,
    }
    fields = {}
    for name, amount in amounts.items():
        if amount < 0 or amount > Decimal("100000000"):
            fields[name] = "Enter an amount from 0 to 100000000."
    if fields:
        raise AppError(422, "Check the salary amounts.", fields)
    return money(base + bonus - advance - deduction)


def get_employee(conn, employee_id: str):
    return conn.execute(
        f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE e.id = %s
        """,
        (str(employee_id),),
    ).fetchone()


def get_employee_by_slug(conn, slug: str):
    return conn.execute(
        f"""
        SELECT {EMPLOYEE_COLUMNS}
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE e.slug = %s
        """,
        (slug,),
    ).fetchone()


def load_actor(conn, employee_id: str):
    row = conn.execute(
        f"""
        SELECT {EMPLOYEE_COLUMNS},
               COALESCE(
                   (
                       SELECT json_agg(json_build_object(
                           'id', g.id,
                           'action', g.action,
                           'effect', g.effect,
                           'source', g.source,
                           'department_id', g.department_id,
                           'can_delegate', g.can_delegate,
                           'granted_by', g.granted_by
                       ))
                       FROM access_grants g
                       WHERE g.employee_id = e.id AND g.active
                   ),
                   '[]'::json
               ) AS _grants
        FROM employees e
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE e.id = %s
        """,
        (str(employee_id),),
    ).fetchone()
    if row is None:
        raise AppError(403, "This login is not linked to an employee.")
    if row["status"] != "Active":
        raise AppError(403, "This account is inactive.")
    grants = row.pop("_grants") or []
    if isinstance(grants, str):
        grants = json.loads(grants)
    actor = dict(row)
    actor["_grants"] = list(grants)
    return actor


_settings_cache = None


def load_settings(conn):
    global _settings_cache
    if _settings_cache is not None:
        return _settings_cache
    row = conn.execute("SELECT * FROM company_settings WHERE id = 1").fetchone()
    if row is None:
        raise AppError(500, "Attendance settings are missing.")
    _settings_cache = row
    return row


def clear_settings_cache() -> None:
    global _settings_cache
    _settings_cache = None


def remember_settings(row) -> None:
    global _settings_cache
    if row is not None:
        _settings_cache = row


def paged(conn, count_sql: str, count_args: list, data_sql: str, data_args: list, page: int, page_size: int):
    with conn.pipeline():
        count_cur = conn.execute(count_sql, count_args)
        data_cur = conn.execute(data_sql, data_args)
    total = count_cur.fetchone()["n"]
    rows = data_cur.fetchall()
    return {"items": list(rows), "page": page, "page_size": page_size, "total": total}


def parse_clock(value: str, field: str):
    from datetime import datetime

    if isinstance(value, str) and len(value) >= 5 and value[2] == ":":
        value = value[:5]
    if not re.fullmatch(r"\d{2}:\d{2}", value or ""):
        raise AppError(422, "Enter a time as HH:MM.", {field: "Use HH:MM."})
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        raise AppError(422, "Enter a time as HH:MM.", {field: "Use HH:MM."}) from None
