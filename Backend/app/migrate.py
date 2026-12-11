import re

from psycopg import sql

from app.config import get_settings
from app.db import connect, run_script
from pathlib import Path


def migration_connect():
    try:
        return connect(direct=True)
    except ConnectionError:
        return connect(direct=False)


def apply_migrations(schema: str | None = None) -> None:
    schema = schema or get_settings().db_schema
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise RuntimeError("Invalid database schema name.")
    conn = migration_connect()
    try:
        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', %s, true)", (schema,))
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version text PRIMARY KEY,
                    applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            folder = Path(__file__).resolve().parents[1] / "migrations"
            for path in sorted(folder.glob("*.sql")):
                applied = conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = %s",
                    (path.name,),
                ).fetchone()
                if applied:
                    continue
                run_script(conn, path.read_text())
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
    finally:
        conn.close()


def drop_schema(schema: str) -> None:
    if schema not in {"crm_test", "crm_load", "crm_auth_copy"}:
        raise RuntimeError("Refusing to drop this schema.")
    conn = migration_connect()
    try:
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
    finally:
        conn.close()


if __name__ == "__main__":
    apply_migrations()
    print(f"Migrations applied to schema {get_settings().db_schema}.")
