"""Short or full load run against a separate crm_load schema.

Example:
  uv run python scripts/load_test.py --users 100 --seconds 600

The demo seed in the crm schema is not modified.
"""

import argparse
import logging
import os
import statistics
import sys
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ENV_PATH = ROOT / ".env"
for line in ENV_PATH.read_text().splitlines():
    if line.startswith("DATABASE_URL=") and "DATABASE_URL" not in os.environ:
        os.environ["DATABASE_URL"] = line.split("=", 1)[1].strip()

os.environ["APP_ENV"] = "test"
os.environ["FILE_SIGNING_SECRET"] = "load-test-signing-secret"
os.environ["DB_SCHEMA"] = "crm_load"
os.environ["DB_POOL_MAX"] = "80"
os.environ.setdefault("LOCAL_STORAGE_DIR", "/tmp/westcrew-load-files")

from app.config import get_settings
from app.migrate import apply_migrations, drop_schema, migration_connect

get_settings.cache_clear()

import httpx
import uvicorn

from app.accounts import create_session

from app.main import app
from app.slugs import slug_base

logging.getLogger("westcrew").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


def prepare(user_count: int) -> list[str]:
    drop_schema("crm_load")
    apply_migrations("crm_load")
    conn = migration_connect()
    tokens = []
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', 'crm_load', true)")
            sales, support = str(uuid.uuid4()), str(uuid.uuid4())
            ceo = str(uuid.uuid4())
            conn.execute("INSERT INTO teams (id, name) VALUES (%s, 'Load Sales'), (%s, 'Load Support')", (sales, support))
            conn.execute(
                """
                INSERT INTO employees (id, name, email, phone, role, joining_date, shift, status, slug)
                VALUES (%s, 'Load CEO', 'load-ceo@westcrewnetworks.com', '+92 300 0000000', 'CEO', '2025-01-01', 'Morning', 'Active', %s)
                """,
                (ceo, slug_base("Load CEO")),
            )
            tokens.append(create_session(conn, ceo))
            for index in range(user_count):
                employee_id = str(uuid.uuid4())
                team = sales if index % 2 == 0 else support
                conn.execute(
                    """
                    INSERT INTO employees
                        (id, team_id, name, email, phone, role, joining_date, shift, status, slug)
                    VALUES (%s, %s, %s, %s, '+92 300 0000001', 'User', '2025-01-01', 'Morning', 'Active', %s)
                    """,
                    (
                        employee_id,
                        team,
                        f"Load User {index}",
                        f"load-user-{index}@westcrewnetworks.com",
                        slug_base(f"Load User {index}"),
                    ),
                )
                deadline = date.today() + timedelta(days=index % 20)
                conn.execute(
                    """
                    INSERT INTO tasks (id, title, assignee_id, team_id, deadline, priority, status, created_by)
                    VALUES (%s, %s, %s, %s, %s, 'Medium', 'Pending', %s)
                    """,
                    (str(uuid.uuid4()), f"Load task {index}", employee_id, team, deadline, ceo),
                )
                tokens.append(create_session(conn, employee_id))
    finally:
        conn.close()
    return tokens


def duplicate_attendance() -> int:
    conn = migration_connect()
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', 'crm_load', true)")
            row = conn.execute(
                """
                SELECT count(*) AS n FROM (
                    SELECT employee_id, shift_date FROM attendance
                    GROUP BY employee_id, shift_date
                    HAVING count(*) > 1
                ) duplicates
                """
            ).fetchone()
            return row["n"]
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    tokens = prepare(args.users)
    config = uvicorn.Config(app, host="127.0.0.1", port=8766, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if httpx.get("http://127.0.0.1:8766/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    latencies = defaultdict(list)
    stats = {"errors": 0, "requests": 0}
    stats_lock = threading.Lock()
    started = time.time()
    stop = started + args.seconds

    def record(ok: bool) -> None:
        with stats_lock:
            stats["requests"] += 1
            if not ok:
                stats["errors"] += 1

    def work(index: int) -> None:
        token = tokens[index % len(tokens)]
        client = httpx.Client(
            base_url="http://127.0.0.1:8766",
            timeout=15,
            cookies={
                "__Host-westcrew_session": token["session"],
                "__Host-westcrew_csrf": token["csrf"],
            },
            headers={"X-CSRF-Token": token["csrf"]},
        )
        if index < min(args.users, 50):
            record(_call(client, "POST", "/api/attendance/check-in", latencies))
        while time.time() < stop:
            for method, path in (("GET", "/api/dashboard"), ("GET", "/api/tasks?page_size=20"), ("GET", "/api/attendance/today?page_size=20")):
                record(_call(client, method, path, latencies))
            time.sleep(0.2)
        client.close()

    def _call(client, method, path, store) -> bool:
        path_key = path.split("?", 1)[0]
        begin = time.perf_counter()
        try:
            response = client.request(method, path)
            store[path_key].append((time.perf_counter() - begin) * 1000)
            return response.status_code < 500
        except httpx.HTTPError:
            store[path_key].append((time.perf_counter() - begin) * 1000)
            return False

    with ThreadPoolExecutor(max_workers=min(args.users, 100)) as pool:
        list(pool.map(work, range(args.users)))
    server.should_exit = True
    thread.join(timeout=5)
    print(f"environment=local uvicorn + Neon schema crm_load")
    print(f"dataset_employees={args.users + 1} tasks={args.users}")
    elapsed = max(time.time() - started, 0.001)
    print(f"duration_seconds={args.seconds} workers={args.users} requests={stats['requests']} requests_per_second={stats['requests'] / elapsed:.2f}")
    print(f"unexpected_error_rate={0 if not stats['requests'] else stats['errors'] / stats['requests']:.4f}")
    print(f"duplicate_attendance={duplicate_attendance()}")
    for path, samples in sorted(latencies.items()):
        ordered = sorted(samples)
        index = max(0, int(len(ordered) * 0.95) - 1)
        print(f"p95_ms {path} {ordered[index]:.1f} n={len(ordered)} median={statistics.median(ordered):.1f}")


if __name__ == "__main__":
    main()
