import os
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
os.environ["APP_ENV"] = "test"
os.environ["DB_SCHEMA"] = "crm_test"
os.environ["FILE_SIGNING_SECRET"] = "test-file-signing-secret"
os.environ["MAILBOX_DIR"] = tempfile.mkdtemp(prefix="westcrew-mail-")
os.environ["PUBLIC_APP_URL"] = "http://localhost:3000"
os.environ["SMTP_HOST"] = ""
os.environ["SMTP_USERNAME"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["AUTH_LOGIN_IP_LIMIT"] = "1000"
os.environ["AUTH_LOGIN_EMAIL_LIMIT"] = "3"
os.environ["AUTH_RECOVERY_IP_LIMIT"] = "1000"
os.environ["AUTH_RECOVERY_EMAIL_LIMIT"] = "30"
os.environ["LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="westcrew-files-")
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000"
os.environ["R2_ACCOUNT_ID"] = ""
os.environ["R2_ACCESS_KEY_ID"] = ""
os.environ["R2_SECRET_ACCESS_KEY"] = ""
os.environ["R2_BUCKET"] = ""
if "DATABASE_URL" not in os.environ:
    for line in ENV_PATH.read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            os.environ["DATABASE_URL"] = line.split("=", 1)[1].strip()

from app.config import get_settings
from app.demo_ids import BILAL, CEO, FATIMA, HINA, OMAR, SARA, USMAN, ZAIN

get_settings.cache_clear()

from app.main import app
from app.migrate import drop_schema, migration_connect
from app.seed import seed

SESSIONS = {}


def open_session(employee_id: str) -> dict:
    from app.accounts import create_session

    conn = migration_connect()
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', 'crm_test', true)")
            return create_session(conn, employee_id)
    finally:
        conn.close()


@pytest.fixture(scope="session")
def base_url():
    drop_schema("crm_test")
    seed("crm_test")
    for name, employee_id in (
        ("ceo", CEO),
        ("bilal", BILAL),
        ("sara", SARA),
        ("usman", USMAN),
        ("hina", HINA),
        ("zain", ZAIN),
        ("omar", OMAR),
        ("fatima", FATIMA),
    ):
        SESSIONS[name] = open_session(employee_id)
    config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = "http://127.0.0.1:8765"
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            response = httpx.get(url + "/api/health", timeout=1)
            if response.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        raise RuntimeError("The API did not start.")
    yield url
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def api(base_url):
    def call(method, path, token=None, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        cookies = dict(kwargs.pop("cookies", {}) or {})
        if isinstance(token, dict):
            cookies["__Host-westcrew_session"] = token["session"]
            cookies["__Host-westcrew_csrf"] = token["csrf"]
            headers.setdefault("X-CSRF-Token", token["csrf"])
        response = httpx.request(
            method,
            base_url + path,
            headers=headers,
            cookies=cookies,
            timeout=40,
            **kwargs,
        )
        return response

    return call


@pytest.fixture
def tokens():
    return SESSIONS


@pytest.fixture
def sql():
    @contextmanager
    def open_conn():
        conn = migration_connect()
        try:
            with conn.transaction():
                conn.execute("SELECT set_config('search_path', 'crm_test', true)")
                conn.execute("SELECT set_config('TimeZone', 'UTC', true)")
                yield conn
        finally:
            conn.close()

    return open_conn


def link_login(sql, employee_id: str) -> dict:
    from app.accounts import create_session

    with sql() as conn:
        return create_session(conn, employee_id)
