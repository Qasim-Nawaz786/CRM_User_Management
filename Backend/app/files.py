import logging
import re
import uuid
from pathlib import Path

from app.errors import AppError
from app.permissions import can_view_cv, can_view_employee
from app.storage import get_storage, new_key, r2_configured, stored_url, validate_upload

logger = logging.getLogger("westcrew")


def clean_name(name: str) -> str:
    base = Path(name or "file").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:120]
    return cleaned or "file"


def authorize_file(conn, actor: dict, file_id: str) -> dict:
    file_row = conn.execute("SELECT * FROM files WHERE id = %s", (str(file_id),)).fetchone()
    if file_row is None:
        raise AppError(404, "We could not find that file.")
    if file_row["kind"] == "photo":
        owner = conn.execute(
            "SELECT id, team_id, status FROM employees WHERE photo_file_id = %s",
            (str(file_id),),
        ).fetchone()
        if owner is None or not can_view_employee(actor, owner, conn):
            raise AppError(403, "You do not have access to this file.")
    else:
        candidate = conn.execute(
            "SELECT id, team_id FROM candidates WHERE cv_file_id = %s",
            (str(file_id),),
        ).fetchone()
        if candidate is None or not can_view_cv(actor, candidate, conn):
            raise AppError(403, "You do not have access to this file.")
    return file_row


def issue_url(conn, actor: dict, file_id: str) -> dict:
    file_row = authorize_file(conn, actor, file_id)
    storage = get_storage()
    if r2_configured():
        url = storage.presign(file_row["object_key"])
    else:
        url = storage.signed_url(str(file_row["id"]), str(actor["id"]))
    logger.info("issued download actor=%s file=%s", actor["id"], file_row["id"])
    return {"url": url, "expires_in": 60, "content_type": file_row["content_type"], "name": file_row["original_name"]}


def store_new_file(conn, storage, *, kind: str, owner_id: str, data: bytes, original_name: str, actor_id: str) -> tuple[str, str]:
    content_type = validate_upload(data, kind)
    key = new_key(kind, owner_id, content_type)
    try:
        storage.put(key, data, content_type)
    except Exception:
        _delete_quiet(storage, key)
        raise AppError(502, "The file could not be stored. The previous file is unchanged.") from None
    file_id = str(uuid.uuid4())
    try:
        conn.execute(
            """
            INSERT INTO files (id, object_key, url, original_name, content_type, size_bytes, kind, uploaded_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (file_id, key, stored_url(key), clean_name(original_name), content_type, len(data), kind, str(actor_id)),
        )
    except Exception:
        _delete_quiet(storage, key)
        raise
    return file_id, key


def discard_replaced(storage, old_key: str | None, old_file_id) -> None:
    if not old_key:
        return
    try:
        storage.delete(old_key)
    except Exception:
        logger.warning("replaced file cleanup failed file=%s", old_file_id)


def _delete_quiet(storage, key: str) -> None:
    try:
        storage.delete(key)
    except Exception:
        logger.warning("incomplete upload cleanup failed")
