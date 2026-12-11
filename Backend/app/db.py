import re
import time
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import get_settings

_pool: ConnectionPool | None = None
_url: str | None = None


def prepare_url(url: str) -> str:
    try:
        with psycopg.connect(url, connect_timeout=20) as conn:
            conn.execute("SELECT 1")
        return url
    except psycopg.Error:
        if "channel_binding" not in url:
            raise ConnectionError("Could not connect to the database.") from None
        cleaned = re.sub(r"([?&])channel_binding=[^&]*&?", r"\1", url).rstrip("?&")
        try:
            with psycopg.connect(cleaned, connect_timeout=20) as conn:
                conn.execute("SELECT 1")
        except psycopg.Error:
            raise ConnectionError("Could not connect to the database.") from None
        return cleaned


def direct_url(url: str) -> str:
    """Use the direct Neon host. The pooler resets session settings between transactions."""
    return url.replace("-pooler.", ".", 1)


def connect(url: str | None = None, *, direct: bool = False):
    settings = get_settings()
    target = url or settings.database_url
    if direct:
        target = direct_url(target)
    target = prepare_url(target)
    conn = psycopg.connect(target, autocommit=True, row_factory=dict_row, connect_timeout=20)
    return conn


def prepare_session(conn) -> None:
    """Apply schema, UTC, and lock timeout once for this physical connection.

    Neon’s pooler runs in transaction mode and discards these settings after
    every transaction, so the application pool uses a direct session instead.
    """
    schema = get_settings().db_schema
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise RuntimeError("Invalid database schema name.")
    conn.execute("SELECT set_config('search_path', %s, false)", (schema,))
    conn.execute("SELECT set_config('TimeZone', 'UTC', false)")
    conn.execute("SELECT set_config('lock_timeout', '8s', false)")
    row = conn.execute(
        """
        SELECT current_setting('search_path') AS sp,
               current_setting('TimeZone') AS tz,
               current_setting('lock_timeout') AS lk
        """
    ).fetchone()
    if schema not in row["sp"].replace('"', "") or row["tz"] != "UTC" or not str(row["lk"]).startswith("8"):
        raise RuntimeError("Database session settings were not applied.")
    conn._westcrew_schema = schema


def init_pool() -> ConnectionPool:
    global _pool, _url
    if _pool is not None:
        return _pool
    settings = get_settings()
    _url = prepare_url(direct_url(settings.database_url))
    _pool = ConnectionPool(
        _url,
        min_size=1,
        max_size=settings.db_pool_max,
        configure=prepare_session,
        kwargs={
            "autocommit": True,
            "row_factory": dict_row,
            "application_name": "westcrew-crm",
            "connect_timeout": 20,
        },
        open=True,
    )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


class _Pipeline:
    def __init__(self, proxy):
        self.proxy = proxy
        self._context = None

    def __enter__(self):
        self._context = self.proxy._conn.pipeline()
        entered = self._context.__enter__()
        self.proxy._depth += 1
        return entered

    def __exit__(self, exc_type, exc, traceback):
        self.proxy._depth -= 1
        result = self._context.__exit__(exc_type, exc, traceback)
        from app.timing import add

        add("trips", 1)
        return result


class QueryProxy:
    """Count network round trips separately from SQL statements."""

    def __init__(self, conn):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_depth", 0)

    def execute(self, *args, **kwargs):
        from app.timing import add

        add("statements", 1)
        if self._depth == 0:
            add("trips", 1)
        return self._conn.execute(*args, **kwargs)

    def pipeline(self):
        return _Pipeline(self)

    def __getattr__(self, name):
        return getattr(self._conn, name)


@contextmanager
def tx(*, readonly: bool = False):
    from app.timing import add

    pool = init_pool()
    started = time.perf_counter()
    with pool.connection() as conn:
        add("pool", (time.perf_counter() - started) * 1000)
        schema = get_settings().db_schema
        if getattr(conn, "_westcrew_schema", None) != schema:
            prepare_session(conn)
        started = time.perf_counter()
        try:
            if readonly:
                yield QueryProxy(conn)
            else:
                add("trips", 1)
                add("statements", 1)
                with conn.transaction():
                    try:
                        yield QueryProxy(conn)
                    finally:
                        add("trips", 1)
                        add("statements", 1)
        finally:
            add("db", (time.perf_counter() - started) * 1000)


def run_script(conn, script: str) -> None:
    statements: list[str] = []
    buffer: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        buffer.append(line)
        if stripped.endswith(";"):
            statement = "\n".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
    trailing = "\n".join(buffer).strip()
    if trailing:
        statements.append(trailing)
    for statement in statements:
        conn.execute(statement)
