import uuid


def write_audit(conn, actor_id, action: str, record_id, subject_id=None, department_id=None, detail=None) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (id, actor_id, action, record_id, subject_id, department_id, detail)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            str(uuid.uuid4()),
            None if actor_id is None else str(actor_id),
            action,
            str(record_id),
            None if subject_id is None else str(subject_id),
            None if department_id is None else str(department_id),
            None if detail is None else str(detail)[:160],
        ),
    )
