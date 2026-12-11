"""Profile slugs stay unique and stable, while API calls keep using the employee id."""

import threading
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from app.demo_ids import CEO, SALES, USMAN
from app.slugs import normalize_slug, slug_base


def _person(name, email, team_id=SALES):
    return {
        "name": name,
        "email": email,
        "phone": "+92 300 5550191",
        "role": "User",
        "team_id": team_id,
        "joining_date": "2026-04-01",
        "shift": "Morning",
    }


def test_slug_text_rules():
    assert slug_base("Ahmed Khan") == "ahmed-khan"
    assert slug_base("  Ahmed   Khan!! ") == "ahmed-khan"
    assert slug_base("!!") == "employee"
    assert slug_base("---") == "employee"
    assert slug_base("11111111-1111-4111-8111-111111111101") == "employee"
    assert normalize_slug("Ahmed-Khan") == "ahmed-khan"
    assert normalize_slug("../secret") is None
    assert normalize_slug("11111111-1111-4111-8111-111111111104") == "11111111-1111-4111-8111-111111111104"


def test_existing_profiles_keep_a_unique_slug(api, tokens, sql):
    ceo = api("GET", f"/api/employees/{CEO}", tokens["ceo"])
    assert ceo.status_code == 200
    assert ceo.json()["id"] == CEO
    assert ceo.json()["slug"] == "ayesha-rahman"
    listed = api("GET", "/api/employees?page_size=50", tokens["ceo"])
    slugs = [row["slug"] for row in listed.json()["items"]]
    assert "usman-ali" in slugs
    assert len(slugs) == len(set(slugs))
    with sql() as conn:
        constraint = conn.execute(
            """
            SELECT 1
            FROM pg_constraint c
            JOIN pg_namespace n ON n.oid = c.connamespace
            WHERE c.conname = 'employees_slug_unique' AND n.nspname = 'crm_test'
            """
        ).fetchone()
    assert constraint is not None


def test_duplicate_names_receive_suffixes_and_unusable_names_use_employee(api, tokens):
    first = api("POST", "/api/employees", tokens["ceo"], json=_person("Copy Person", "copy.one@westcrewnetworks.com"))
    second = api("POST", "/api/employees", tokens["ceo"], json=_person("Copy Person", "copy.two@westcrewnetworks.com"))
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["slug"] == "copy-person"
    assert second.json()["slug"] == "copy-person-2"
    assert first.json()["id"] != second.json()["id"]

    blank = api("POST", "/api/employees", tokens["ceo"], json=_person("!!", "blank.one@westcrewnetworks.com"))
    marks = api("POST", "/api/employees", tokens["ceo"], json=_person("@@", "blank.two@westcrewnetworks.com"))
    assert blank.status_code == 200, blank.text
    assert marks.status_code == 200, marks.text
    assert blank.json()["slug"] == "employee"
    assert marks.json()["slug"] == "employee-2"

    repeated = api("POST", "/api/employees", tokens["ceo"], json=_person("Other Copy", "copy.one@westcrewnetworks.com"))
    assert repeated.status_code == 409


def test_same_name_created_together_both_succeed(base_url):
    from app.db import tx
    from app.people import create_employee
    from app.query import load_actor
    import app.people as people

    barrier = threading.Barrier(2)
    started = set()
    guard = threading.Lock()
    original = people.next_slug

    def waiting(conn, name):
        if slug_base(name) == "race-person":
            with guard:
                ident = threading.get_ident()
                fresh = ident not in started
                if fresh:
                    started.add(ident)
            if fresh:
                barrier.wait(timeout=20)
        return original(conn, name)

    people.next_slug = waiting
    results = []
    errors = []

    def make(email):
        try:
            with tx() as conn:
                actor = load_actor(conn, CEO)
                data = SimpleNamespace(
                    name="Race Person",
                    email=email,
                    phone="+92 300 5550192",
                    role="User",
                    team_id=SALES,
                    joining_date=date(2026, 4, 2),
                    shift="Morning",
                )
                created = create_employee(conn, actor, data)
                results.append((str(created["id"]), created["slug"]))
        except Exception as exc:  # noqa: BLE001 - the assertion reports the thread failure
            errors.append(repr(exc))

    try:
        threads = [
            threading.Thread(target=make, args=(f"race.{uuid.uuid4().hex[:8]}@westcrewnetworks.com",))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=40)
    finally:
        people.next_slug = original

    assert not errors, errors
    assert len(results) == 2
    assert results[0][0] != results[1][0]
    assert sorted(slug for _employee_id, slug in results) == ["race-person", "race-person-2"]


def test_name_edit_keeps_the_slug_and_the_id_still_operates(api, tokens):
    created = api("POST", "/api/employees", tokens["ceo"], json=_person("Slug Stable", "slug.stable@westcrewnetworks.com"))
    assert created.status_code == 200, created.text
    employee_id = created.json()["id"]
    slug = created.json()["slug"]
    assert slug == "slug-stable"

    renamed = api("PATCH", f"/api/employees/{employee_id}", tokens["ceo"], json={"name": "Completely Different"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["id"] == employee_id
    assert renamed.json()["slug"] == slug
    assert renamed.json()["name"] == "Completely Different"

    by_slug = api("GET", f"/api/employees/by-slug/{slug}", tokens["ceo"])
    assert by_slug.status_code == 200
    assert by_slug.json()["id"] == employee_id
    assert by_slug.json()["name"] == "Completely Different"
    assert api("GET", "/api/employees/by-slug/completely-different", tokens["ceo"]).status_code == 404

    summary = api("GET", f"/api/employees/{employee_id}/summary", tokens["ceo"])
    assert summary.status_code == 200
    assert summary.json()["employee_id"] == employee_id
    assert api("GET", f"/api/employees/{slug}/summary", tokens["ceo"]).status_code == 422


def test_old_id_still_resolves_and_other_departments_stay_hidden(api, tokens):
    own = api("GET", "/api/employees/by-slug/usman-ali", tokens["usman"])
    assert own.status_code == 200
    assert own.json()["id"] == USMAN
    hidden = api("GET", "/api/employees/by-slug/usman-ali", tokens["sara"])
    assert hidden.status_code == 403
    assert "slug" not in hidden.json()
    assert api("GET", f"/api/employees/{USMAN}", tokens["sara"]).status_code == 403
    booked = api("GET", f"/api/employees/{USMAN}", tokens["ceo"])
    assert booked.status_code == 200
    assert booked.json()["slug"] == "usman-ali"
    assert api("GET", "/api/employees/by-slug/not-a-person", tokens["ceo"]).status_code == 404


def test_migration_backfill_suffixes_existing_rows(base_url):
    from app.migrate import migration_connect

    script = (Path(__file__).resolve().parents[1] / "migrations" / "005_profile_slugs.sql").read_text()
    update = script.split("ALTER TABLE employees ADD COLUMN slug text;", 1)[1]
    update = update.split("ALTER TABLE employees ALTER COLUMN slug SET NOT NULL;", 1)[0].strip()
    conn = migration_connect()
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('search_path', 'crm_test', true)")
            conn.execute("SELECT set_config('TimeZone', 'UTC', true)")
            conn.execute("ALTER TABLE employees DROP CONSTRAINT employees_slug_unique")
            conn.execute("ALTER TABLE employees ALTER COLUMN slug DROP NOT NULL")
            conn.execute("UPDATE employees SET slug = NULL")
            older = str(uuid.uuid4())
            newer = str(uuid.uuid4())
            blank = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO employees
                    (id, team_id, name, email, phone, role, joining_date, shift, status, created_at)
                VALUES
                    (%s, %s, 'Backfill Khan', 'backfill.old@westcrewnetworks.com', '03001110001', 'User', '2026-01-01', 'Morning', 'Active', '2020-01-01'),
                    (%s, %s, 'Backfill Khan', 'backfill.new@westcrewnetworks.com', '03001110002', 'User', '2026-01-01', 'Morning', 'Active', '2024-01-01'),
                    (%s, %s, '!!', 'backfill.blank@westcrewnetworks.com', '03001110003', 'User', '2026-01-01', 'Morning', 'Active', '2024-02-01')
                """,
                (older, SALES, newer, SALES, blank, SALES),
            )
            conn.execute(update)
            rows = conn.execute(
                "SELECT id, slug FROM employees WHERE email LIKE 'backfill.%' ORDER BY created_at, id"
            ).fetchall()
            kept = conn.execute("SELECT slug FROM employees WHERE id = %s", (CEO,)).fetchone()
            assert [row["slug"] for row in rows] == ["backfill-khan", "backfill-khan-2", "employee"]
            assert kept["slug"] == "ayesha-rahman"
            raise _Rollback()
    except _Rollback:
        return
    finally:
        conn.close()


class _Rollback(Exception):
    pass
