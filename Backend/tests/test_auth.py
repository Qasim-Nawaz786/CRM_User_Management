"""Self-hosted sessions, invites, recovery, CSRF, and rate limits."""

import os
import threading
import uuid
from pathlib import Path

from app.demo_ids import SALES, USMAN
from app.limit import hit_shared


def test_smtp_without_a_password_stays_on_the_local_mailbox():
    from app.mailbox import _smtp_ready

    class Ready:
        smtp_host = "smtp.example.com"
        smtp_username = ""
        smtp_password = ""

    class Incomplete:
        smtp_host = "smtp.gmail.com"
        smtp_username = "person@example.com"
        smtp_password = ""

    class Configured:
        smtp_host = "smtp.example.com"
        smtp_username = "person@example.com"
        smtp_password = "secret"

    assert not _smtp_ready(type("Empty", (), {"smtp_host": "", "smtp_username": "", "smtp_password": ""})())
    assert _smtp_ready(Ready())
    assert not _smtp_ready(Incomplete())
    assert _smtp_ready(Configured())


def test_port_465_uses_implicit_tls_over_ipv4(monkeypatch):
    import socket

    from app.mailbox import _ipv4_endpoint, _smtp

    def fake_lookup(host, port, family, socktype):
        assert family == socket.AF_INET
        assert socktype == socket.SOCK_STREAM
        return [(family, socktype, 6, "", ("1.2.3.4", port))]

    monkeypatch.setattr("app.mailbox.socket.getaddrinfo", fake_lookup)
    assert _ipv4_endpoint("smtp.gmail.com", 465) == ("1.2.3.4", 465)

    opened = {}

    class FakeClient:
        def __init__(self, host, port, timeout):
            opened["host"] = host
            opened["port"] = port
            opened["timeout"] = timeout
            opened["kind"] = self.kind

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, username, password):
            opened["login"] = (username, password)

        def send_message(self, message):
            opened["from"] = message["From"]

        def starttls(self):
            opened["starttls"] = True

    class FakeSSL(FakeClient):
        kind = "ssl"

    class FakePlain(FakeClient):
        kind = "plain"

    monkeypatch.setattr("app.mailbox._SMTP4_SSL", FakeSSL)
    monkeypatch.setattr("app.mailbox._SMTP4", FakePlain)
    settings = type(
        "Settings",
        (),
        {
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "smtp_tls": True,
            "smtp_username": "person@example.com",
            "smtp_password": "secret",
            "smtp_from": "person@example.com",
        },
    )()
    _smtp(settings, "to@example.com", "Hello", "body")
    assert opened["kind"] == "ssl"
    assert opened["port"] == 465
    assert opened["login"] == ("person@example.com", "secret")
    assert "starttls" not in opened

    settings.smtp_port = 587
    _smtp(settings, "to@example.com", "Hello", "body")
    assert opened["kind"] == "plain"
    assert opened["starttls"] is True


def _csrf(api):
    issued = api("GET", "/api/auth/csrf")
    assert issued.status_code == 200, issued.text
    token = issued.json()["csrf_token"]
    return token, {"__Host-westcrew_csrf": token}


def _login(api, email, password):
    token, cookies = _csrf(api)
    response = api(
        "POST",
        "/api/auth/login",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": email, "password": password},
    )
    return response


def _session_from(response):
    session = ""
    csrf = ""
    for header in response.headers.get_list("set-cookie"):
        if header.startswith("__Host-westcrew_session="):
            session = header.split("=", 1)[1].split(";", 1)[0]
        if header.startswith("__Host-westcrew_csrf="):
            csrf = header.split("=", 1)[1].split(";", 1)[0]
    return {"session": session, "csrf": csrf}


def _link(email, page):
    folder = Path(os.environ["MAILBOX_DIR"])
    matches = sorted(folder.glob("*.eml"), key=lambda path: path.stat().st_mtime)
    for path in reversed(matches):
        text = path.read_text(encoding="utf-8")
        if email not in text or f"/{page}#" not in text:
            continue
        for line in text.splitlines():
            if f"/{page}#" in line:
                return line.strip().split("#", 1)[1]
    raise AssertionError(f"No {page} message for {email}")


def test_dev_login_is_gone_and_profiles_hide_credentials(api, tokens):
    assert api("POST", "/api/auth/dev-login", json={"email": "ceo@westcrewnetworks.com", "password": "x"}).status_code == 404
    me = api("GET", "/api/me", tokens["ceo"])
    assert me.status_code == 200, me.text
    assert "password" not in me.json()
    assert "password_hash" not in me.json()
    listed = api("GET", "/api/employees?page_size=5", tokens["ceo"])
    assert "password_hash" not in listed.text


def test_login_messages_are_generic_and_rate_limited(api, sql):
    missing = _login(api, "nobody@westcrewnetworks.com", "not-a-real-password")
    assert missing.status_code == 401
    assert missing.json()["message"] == "Email or password is incorrect."
    wrong = _login(api, "ceo@westcrewnetworks.com", "not-a-real-password")
    assert wrong.status_code == 401
    assert wrong.json()["message"] == missing.json()["message"]
    for _ in range(3):
        _login(api, "limited.person@westcrewnetworks.com", "not-a-real-password")
    blocked = _login(api, "limited.person@westcrewnetworks.com", "not-a-real-password")
    assert blocked.status_code == 429
    hit_shared("auth-test-bucket", 1, 60)
    try:
        hit_shared("auth-test-bucket", 1, 60)
        raised = False
    except Exception as exc:
        raised = True
        assert exc.status == 429
    assert raised
    assert sql


def test_reset_without_a_password_sends_nothing(api):
    token, cookies = _csrf(api)
    folder = Path(os.environ["MAILBOX_DIR"])
    before = set(folder.glob("*.eml"))
    response = api(
        "POST",
        "/api/auth/forgot",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": "ceo@westcrewnetworks.com"},
    )
    assert response.status_code == 200
    assert response.json()["message"].startswith("If an account can sign in")
    assert set(folder.glob("*.eml")) == before


def test_invite_respects_permission_and_department(api, tokens, sql):
    from app.demo_ids import BILAL

    cross = api("POST", f"/api/employees/{USMAN}/invite", tokens["sara"])
    assert cross.status_code == 403
    assert "95000" not in cross.text
    member = api("POST", f"/api/employees/{BILAL}/invite", tokens["usman"])
    assert member.status_code == 403
    with sql() as conn:
        tokens_sent = conn.execute(
            "SELECT count(*) AS n FROM auth_tokens WHERE employee_id IN (%s, %s)",
            (USMAN, BILAL),
        ).fetchone()["n"]
    assert tokens_sent == 0


def test_csrf_blocks_a_state_change_and_leaves_the_record(api, tokens, sql):
    before = api("GET", "/api/me", tokens["ceo"]).json()["phone"] if False else None
    with sql() as conn:
        before = conn.execute("SELECT phone FROM employees WHERE id = %s", (USMAN,)).fetchone()["phone"]
    forged = api(
        "PATCH",
        f"/api/employees/{USMAN}",
        cookies={"__Host-westcrew_session": tokens["ceo"]["session"]},
        headers={"X-CSRF-Token": "not-the-token"},
        json={"phone": "03009998877"},
    )
    assert forged.status_code == 403
    with sql() as conn:
        phone = conn.execute("SELECT phone FROM employees WHERE id = %s", (USMAN,)).fetchone()["phone"]
    assert phone == before


def test_invite_reset_logout_and_reuse(api, tokens, sql):
    created = api(
        "POST",
        "/api/employees",
        tokens["ceo"],
        json={
            "name": "Invite Person",
            "email": "invite.person@westcrewnetworks.com",
            "phone": "+92 300 5550199",
            "role": "User",
            "team_id": SALES,
            "joining_date": "2026-04-01",
            "shift": "Morning",
        },
    )
    assert created.status_code == 200, created.text
    employee_id = created.json()["id"]
    assert created.json()["role"] == "User"
    token, cookies = _csrf(api)
    invited = api(
        "POST",
        "/api/auth/invite",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"token": _link("invite.person@westcrewnetworks.com", "invite"), "password": "first-password-1", "role": "CEO", "team_id": None},
    )
    assert invited.status_code == 200, invited.text
    with sql() as conn:
        role = conn.execute("SELECT role, team_id FROM employees WHERE id = %s", (employee_id,)).fetchone()
    assert role["role"] == "User"
    assert str(role["team_id"]) == SALES
    logged_in = _login(api, "invite.person@westcrewnetworks.com", "first-password-1")
    assert logged_in.status_code == 200, logged_in.text
    assert "password_hash" not in logged_in.json()
    session = _session_from(logged_in)
    assert session["session"]
    token, cookies = _csrf(api)
    forgot = api(
        "POST",
        "/api/auth/forgot",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": "invite.person@westcrewnetworks.com"},
    )
    assert forgot.status_code == 200
    assert "reset link" in forgot.json()["message"]
    unknown = api(
        "POST",
        "/api/auth/forgot",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": "missing.person@westcrewnetworks.com"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["message"] == forgot.json()["message"]
    reset_token = _link("invite.person@westcrewnetworks.com", "reset-password")
    token, cookies = _csrf(api)
    changed = api(
        "POST",
        "/api/auth/reset",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"token": reset_token, "password": "second-password-2"},
    )
    assert changed.status_code == 200, changed.text
    assert api("GET", "/api/me", session).status_code == 401
    reused = api(
        "POST",
        "/api/auth/reset",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"token": reset_token, "password": "third-password-3"},
    )
    assert reused.status_code == 400
    again = _login(api, "invite.person@westcrewnetworks.com", "second-password-2")
    assert again.status_code == 200, again.text
    fresh = _session_from(again)
    logged_out = api("POST", "/api/auth/logout", fresh)
    assert logged_out.status_code == 200
    assert api("GET", "/api/me", fresh).status_code == 401
    token, cookies = _csrf(api)
    assert api(
        "POST",
        "/api/auth/forgot",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": "invite.person@westcrewnetworks.com"},
    ).status_code == 200
    expired_token = _link("invite.person@westcrewnetworks.com", "reset-password")
    with sql() as conn:
        conn.execute(
            """
            UPDATE auth_tokens
            SET created_at = now() - interval '2 hours', expires_at = now() - interval '1 minute'
            WHERE employee_id = %s AND purpose = 'reset' AND used_at IS NULL
            """,
            (employee_id,),
        )
        before = conn.execute(
            "SELECT password_hash FROM password_credentials WHERE employee_id = %s",
            (employee_id,),
        ).fetchone()["password_hash"]
    token, cookies = _csrf(api)
    expired = api(
        "POST",
        "/api/auth/reset",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"token": expired_token, "password": "expired-password-4"},
    )
    assert expired.status_code == 400
    with sql() as conn:
        after = conn.execute(
            "SELECT password_hash FROM password_credentials WHERE employee_id = %s",
            (employee_id,),
        ).fetchone()["password_hash"]
    assert after == before


def test_one_reset_wins_when_the_same_link_is_submitted_together(api, tokens, sql):
    email = f"race.reset.{uuid.uuid4().hex[:8]}@westcrewnetworks.com"
    created = api(
        "POST",
        "/api/employees",
        tokens["ceo"],
        json={
            "name": "Race Reset",
            "email": email,
            "phone": "+92 300 5550188",
            "role": "User",
            "team_id": SALES,
            "joining_date": "2026-04-02",
            "shift": "Morning",
        },
    )
    assert created.status_code == 200, created.text
    token, cookies = _csrf(api)
    assert api(
        "POST",
        "/api/auth/invite",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"token": _link(email, "invite"), "password": "race-password-1"},
    ).status_code == 200
    token, cookies = _csrf(api)
    assert api(
        "POST",
        "/api/auth/forgot",
        headers={"X-CSRF-Token": token},
        cookies=cookies,
        json={"email": email},
    ).status_code == 200
    reset_token = _link(email, "reset-password")
    results = []

    def submit():
        csrf, jar = _csrf(api)
        results.append(
            api(
                "POST",
                "/api/auth/reset",
                headers={"X-CSRF-Token": csrf},
                cookies=jar,
                json={"token": reset_token, "password": "race-password-2"},
            ).status_code
        )

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=40)
    assert sorted(results) == [200, 400]


def test_idle_and_absolute_session_expiry(api, tokens, sql):
    email = f"expiry.{uuid.uuid4().hex[:8]}@westcrewnetworks.com"
    created = api(
        "POST",
        "/api/employees",
        tokens["ceo"],
        json={
            "name": "Expiry Person",
            "email": email,
            "phone": "+92 300 5550177",
            "role": "User",
            "team_id": SALES,
            "joining_date": "2026-04-03",
            "shift": "Morning",
        },
    )
    assert created.status_code == 200, created.text
    csrf, jar = _csrf(api)
    assert api(
        "POST",
        "/api/auth/invite",
        headers={"X-CSRF-Token": csrf},
        cookies=jar,
        json={"token": _link(email, "invite"), "password": "expiry-password-1"},
    ).status_code == 200
    logged_in = _login(api, email, "expiry-password-1")
    session = _session_from(logged_in)
    assert api("GET", "/api/me", session).status_code == 200
    with sql() as conn:
        conn.execute(
            "UPDATE sessions SET last_seen_at = now() - interval '2 hours' WHERE employee_id = %s",
            (created.json()["id"],),
        )
    assert api("GET", "/api/me", session).status_code == 401
    logged_in = _login(api, email, "expiry-password-1")
    session = _session_from(logged_in)
    with sql() as conn:
        conn.execute(
            """
            UPDATE sessions
            SET created_at = now() - interval '13 hours', expires_at = now() - interval '1 minute'
            WHERE employee_id = %s AND revoked_at IS NULL
            """,
            (created.json()["id"],),
        )
    assert api("GET", "/api/me", session).status_code == 401


def test_auth_migration_keeps_salary_and_delegated_access():
    from app.db import run_script
    from app.migrate import drop_schema, migration_connect

    drop_schema("crm_auth_copy")
    conn = migration_connect()
    team_id = str(uuid.uuid4())
    manager_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    try:
        with conn.transaction():
            conn.execute("CREATE SCHEMA crm_auth_copy")
            conn.execute("SELECT set_config('search_path', 'crm_auth_copy', true)")
            folder = Path(__file__).resolve().parents[1] / "migrations"
            pending = None
            for path in sorted(folder.glob("*.sql")):
                if path.name == "006_auth.sql":
                    pending = path
                    continue
                run_script(conn, path.read_text())
            conn.execute("INSERT INTO teams (id, name) VALUES (%s, 'Copy Team')", (team_id,))
            conn.execute(
                """
                INSERT INTO employees
                    (id, auth_user_id, team_id, name, email, phone, role, joining_date, shift, status, slug)
                VALUES
                    (%s, %s, %s, 'Copy Manager', 'copy.manager@westcrewnetworks.com', '03001112233', 'Manager', '2026-01-01', 'Morning', 'Active', 'copy-manager'),
                    (%s, %s, %s, 'Copy Member', 'copy.member@westcrewnetworks.com', '03001112234', 'User', '2026-01-01', 'Morning', 'Active', 'copy-member')
                """,
                (manager_id, manager_id, team_id, member_id, str(uuid.uuid4()), team_id),
            )
            conn.execute(
                """
                INSERT INTO salary_records
                    (id, employee_id, payroll_month, base_salary, bonus, advance, deduction, net_salary, updated_by)
                VALUES (%s, %s, '2026-11-01', 100, 20, 10, 0, 110, %s)
                """,
                (str(uuid.uuid4()), member_id, manager_id),
            )
            conn.execute(
                """
                INSERT INTO access_grants
                    (id, employee_id, action, effect, source, department_id, can_delegate, granted_by)
                VALUES (%s, %s, 'employees.edit_name', 'allow', 'manager', %s, false, %s)
                """,
                (str(uuid.uuid4()), member_id, team_id, manager_id),
            )
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', 'crm_auth_copy', true)")
            run_script(conn, pending.read_text())
            salary = conn.execute(
                "SELECT net_salary FROM salary_records WHERE employee_id = %s",
                (member_id,),
            ).fetchone()
            grant = conn.execute(
                "SELECT action, source FROM access_grants WHERE employee_id = %s AND active",
                (member_id,),
            ).fetchone()
            column = conn.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'crm_auth_copy' AND table_name = 'employees' AND column_name = 'auth_user_id'
                """
            ).fetchone()
            passwords = conn.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = 'crm_auth_copy' AND table_name = 'password_credentials'"
            ).fetchone()
            kept = conn.execute("SELECT id FROM employees WHERE id = %s", (manager_id,)).fetchone()
        assert str(kept["id"]) == manager_id
        assert str(salary["net_salary"]) in {"110.00", "110"}
        assert grant["action"] == "employees.edit_name"
        assert grant["source"] == "manager"
        assert column is None
        assert passwords is not None
    finally:
        conn.close()
        drop_schema("crm_auth_copy")
