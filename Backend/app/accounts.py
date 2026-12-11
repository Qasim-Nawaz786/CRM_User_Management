"""Server sessions, invites, and password recovery.

Session tokens and invite links are stored only as digests. The raw values are
returned to the browser or the mailbox, never to the log.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from app.config import get_settings
from app.errors import AppError
from app.mailbox import deliver
from app.passwords import hash_password, needs_rehash, verify_password
from app.query import get_employee

SESSION_COOKIE = "__Host-westcrew_session"
CSRF_COOKIE = "__Host-westcrew_csrf"
GENERIC_LOGIN = "Email or password is incorrect."
GENERIC_RESET = "If an account can sign in with that email, a reset link is on its way."
GENERIC_LINK = "This link is invalid or has expired."


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _random() -> str:
    return secrets.token_urlsafe(32)


def create_session(conn, employee_id: str) -> dict:
    settings = get_settings()
    raw = _random()
    csrf = _random()
    conn.execute(
        """
        INSERT INTO sessions (id, employee_id, token_hash, csrf_hash, expires_at)
        VALUES (%s, %s, %s, %s, now() + make_interval(hours => %s))
        """,
        (str(uuid.uuid4()), str(employee_id), digest(raw), digest(csrf), settings.session_absolute_hours),
    )
    return {"session": raw, "csrf": csrf}


def revoke_sessions(conn, employee_id: str) -> None:
    conn.execute(
        "UPDATE sessions SET revoked_at = now() WHERE employee_id = %s AND revoked_at IS NULL",
        (str(employee_id),),
    )


def revoke_current(conn, raw_token: str) -> None:
    if not raw_token:
        return
    conn.execute(
        "UPDATE sessions SET revoked_at = now() WHERE token_hash = %s AND revoked_at IS NULL",
        (digest(raw_token),),
    )


def load_actor_from_session(conn, raw_token: str) -> dict:
    import json

    from app.query import EMPLOYEE_COLUMNS

    if not raw_token:
        raise AppError(401, "Sign in again.")
    settings = get_settings()
    row = conn.execute(
        f"""
        WITH open_session AS (
            SELECT id, employee_id, csrf_hash, last_seen_at
            FROM sessions
            WHERE token_hash = %s
              AND revoked_at IS NULL
              AND expires_at > now()
              AND last_seen_at > now() - (%s * interval '1 minute')
        ),
        touched AS (
            UPDATE sessions AS s
            SET last_seen_at = now()
            FROM open_session
            WHERE s.id = open_session.id
              AND open_session.last_seen_at < now() - interval '60 seconds'
            RETURNING s.id
        )
        SELECT {EMPLOYEE_COLUMNS},
               open_session.csrf_hash AS _csrf_hash,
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
        FROM open_session
        JOIN employees e ON e.id = open_session.employee_id
        LEFT JOIN teams t ON t.id = e.team_id
        WHERE (SELECT count(*) FROM touched) >= 0
        """,
        (digest(raw_token), settings.session_idle_minutes),
    ).fetchone()
    if row is None:
        raise AppError(401, "Sign in again.")
    if row["status"] != "Active":
        revoke_current(conn, raw_token)
        raise AppError(403, "This account is inactive.")
    grants = row.pop("_grants") or []
    if isinstance(grants, str):
        grants = json.loads(grants)
    actor = dict(row)
    actor["_grants"] = list(grants)
    return actor


def assert_origin(request) -> None:
    origin = (request.headers.get("origin") or "").rstrip("/")
    if not origin:
        return
    settings = get_settings()
    allowed = {item.strip().rstrip("/") for item in settings.allowed_origins.split(",") if item.strip()}
    if settings.public_app_url:
        allowed.add(settings.public_app_url.rstrip("/"))
    if origin not in allowed:
        raise AppError(403, "Refresh the page and try again.")


def assert_double_submit(request) -> None:
    header = request.headers.get("x-csrf-token", "")
    cookie = request.cookies.get(CSRF_COOKIE, "")
    if not header or not cookie or not hmac.compare_digest(header, cookie):
        raise AppError(403, "Refresh the page and try again.")


def assert_session_csrf(request, csrf_hash: str) -> None:
    assert_double_submit(request)
    header = request.headers.get("x-csrf-token", "")
    if not hmac.compare_digest(digest(header), csrf_hash):
        raise AppError(403, "Refresh the page and try again.")


def issue_csrf() -> str:
    return _random()


def authenticate(conn, email: str, password: str) -> dict:
    from app.access import capabilities

    row = conn.execute(
        """
        SELECT e.id, e.status, p.password_hash
        FROM employees e
        LEFT JOIN password_credentials p ON p.employee_id = e.id
        WHERE lower(e.email) = lower(%s)
        """,
        (email.strip(),),
    ).fetchone()
    password_hash = row["password_hash"] if row else None
    if not verify_password(password_hash, password) or row is None or row["status"] != "Active":
        raise AppError(401, GENERIC_LOGIN)
    if needs_rehash(password_hash):
        conn.execute(
            "UPDATE password_credentials SET password_hash = %s, updated_at = now() WHERE employee_id = %s",
            (hash_password(password), str(row["id"])),
        )
    session = create_session(conn, row["id"])
    from app.query import load_actor

    actor = load_actor(conn, row["id"])
    public = {key: value for key, value in actor.items() if not str(key).startswith("_")}
    public["capabilities"] = capabilities(conn, actor)
    public["department_id"] = public.get("team_id")
    public["department_name"] = public.get("team_name")
    return {"employee": public, "session": session["session"], "csrf": session["csrf"]}


def request_reset(conn, email: str) -> None:
    employee = conn.execute(
        "SELECT id, email, status FROM employees WHERE lower(email) = lower(%s)",
        (email.strip(),),
    ).fetchone()
    if employee is None or employee["status"] != "Active":
        return
    if conn.execute(
        "SELECT 1 FROM password_credentials WHERE employee_id = %s",
        (str(employee["id"]),),
    ).fetchone() is None:
        return
    raw = _store_token(conn, employee, "reset", hours=1)
    deliver(
        employee["email"],
        "Reset your Westcrew Networks password",
        "\n".join(
            [
                "A password reset was requested for your Westcrew Networks account.",
                "Open the link below to choose a new password. It expires in 1 hour and works once.",
                f"{_link('reset-password', raw)}",
                "If you did not ask for this, you can ignore this message.",
            ]
        ),
    )


def _store_token(conn, employee, purpose: str, *, hours: int) -> str:
    raw = _random()
    conn.execute(
        """
        UPDATE auth_tokens
        SET used_at = now()
        WHERE employee_id = %s AND purpose = %s AND used_at IS NULL
        """,
        (str(employee["id"]), purpose),
    )
    conn.execute(
        """
        INSERT INTO auth_tokens (id, employee_id, email, purpose, token_hash, expires_at)
        VALUES (%s, %s, %s, %s, %s, now() + make_interval(hours => %s))
        """,
        (str(uuid.uuid4()), str(employee["id"]), employee["email"].strip().lower(), purpose, digest(raw), hours),
    )
    return raw


def deliver_invite(conn, employee) -> None:
    if employee["status"] != "Active":
        raise AppError(403, "This account is inactive.")
    raw = _store_token(conn, employee, "invite", hours=48)
    deliver(
        employee["email"],
        "Set your Westcrew Networks password",
        "\n".join(
            [
                f"{employee['name']}, you are invited to Westcrew Networks.",
                "Open the link below to choose a password. It expires in 48 hours and works once.",
                "Your role and department are already set. This link cannot change them.",
                f"{_link('invite', raw)}",
            ]
        ),
    )


def accept_invite(conn, token: str, password: str) -> None:
    _consume_and_set_password(conn, token, password, "invite")


def reset_password(conn, token: str, password: str) -> None:
    _consume_and_set_password(conn, token, password, "reset")


def _consume_and_set_password(conn, token: str, password: str, purpose: str) -> None:
    if len(password) < 8 or len(password) > 200:
        raise AppError(422, "Use a password of 8 to 200 characters.", {"password": "Use 8 to 200 characters."})
    consumed = conn.execute(
        """
        UPDATE auth_tokens
        SET used_at = now()
        WHERE token_hash = %s
          AND purpose = %s
          AND used_at IS NULL
          AND expires_at > now()
        RETURNING employee_id, email
        """,
        (digest(token), purpose),
    ).fetchone()
    if consumed is None:
        raise AppError(400, GENERIC_LINK)
    employee = get_employee(conn, consumed["employee_id"])
    if employee is None or employee["status"] != "Active" or employee["email"].strip().lower() != consumed["email"]:
        raise AppError(400, GENERIC_LINK)
    conn.execute(
        """
        INSERT INTO password_credentials (employee_id, password_hash)
        VALUES (%s, %s)
        ON CONFLICT (employee_id) DO UPDATE
        SET password_hash = EXCLUDED.password_hash, updated_at = now()
        """,
        (str(employee["id"]), hash_password(password)),
    )
    revoke_sessions(conn, employee["id"])


def issue_recovery_link(conn, email: str) -> str:
    employee = conn.execute(
        "SELECT id, email, status, role FROM employees WHERE lower(email) = lower(%s)",
        (email.strip(),),
    ).fetchone()
    if employee is None or employee["status"] != "Active" or employee["role"] != "CEO":
        raise SystemExit("No active CEO uses that email.")
    raw = _store_token(conn, employee, "reset", hours=1)
    return _link("reset-password", raw)


def _link(page: str, raw: str) -> str:
    base = get_settings().public_app_url.rstrip("/")
    return f"{base}/{page}#{raw}"
