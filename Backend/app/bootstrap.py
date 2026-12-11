"""One-time CEO password setup. Refuses to replace a password that already exists."""

import argparse
import getpass

from app.config import get_settings
from app.db import tx
from app.passwords import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description="Set the first CEO password.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", default="")
    args = parser.parse_args()
    password = args.password or getpass.getpass("New CEO password: ")
    if len(password) < 8 or len(password) > 200:
        raise SystemExit("Use a password of 8 to 200 characters.")
    with tx() as conn:
        existing = conn.execute(
            """
            SELECT 1
            FROM password_credentials p
            JOIN employees e ON e.id = p.employee_id
            WHERE e.role = 'CEO'
            """
        ).fetchone()
        if existing:
            raise SystemExit("A CEO password is already set. Recover it with python -m app.recover_ceo.")
        employee = conn.execute(
            """
            SELECT id FROM employees
            WHERE lower(email) = lower(%s) AND role = 'CEO' AND status = 'Active'
            """,
            (args.email.strip(),),
        ).fetchone()
        if employee is None:
            raise SystemExit("No active CEO uses that email.")
        conn.execute(
            """
            INSERT INTO password_credentials (employee_id, password_hash)
            VALUES (%s, %s)
            """,
            (str(employee["id"]), hash_password(password)),
        )
    print(f"CEO password set for {args.email.strip().lower()}.")
    print(f"Schema: {get_settings().db_schema}")


if __name__ == "__main__":
    main()
