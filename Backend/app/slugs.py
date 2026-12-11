"""Readable, stable profile addresses.

The slug is chosen once, when the employee is created. Renaming an employee
does not change it, so a bookmarked /users/ahmed-khan path keeps working.
"""

import re

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_MAX_BASE = 80


def slug_base(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:_MAX_BASE].strip("-")
    if not base or _UUID_RE.fullmatch(base):
        return "employee"
    return base


def normalize_slug(value: str) -> str | None:
    candidate = (value or "").strip().lower()
    if not candidate or len(candidate) > 120 or not SLUG_RE.fullmatch(candidate):
        return None
    return candidate


def next_slug(conn, name: str) -> str:
    """Return a slug that is free as of this statement.

    Two concurrent creates can still choose the same value. The unique
    constraint rejects the loser, and the insert retries with a new suffix.
    """
    base = slug_base(name)
    rows = conn.execute(
        "SELECT slug FROM employees WHERE slug = %s OR slug LIKE %s",
        (base, f"{base}-%"),
    ).fetchall()
    used: set[int] = set()
    prefix = f"{base}-"
    for row in rows:
        slug = row["slug"]
        if slug == base:
            used.add(1)
            continue
        suffix = slug[len(prefix) :]
        if suffix.isdigit():
            used.add(int(suffix))
    number = 1
    while number in used:
        number += 1
    if number == 1:
        return base
    return f"{base}-{number}"
