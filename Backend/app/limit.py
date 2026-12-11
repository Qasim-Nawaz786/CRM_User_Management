import time
from collections import defaultdict, deque

from app.errors import AppError

_hits: dict[str, deque] = defaultdict(deque)


def reset() -> None:
    _hits.clear()


def hit_shared(bucket: str, limit: int, window_seconds: int) -> None:
    """Count an authentication attempt in Postgres so every API worker shares the limit."""
    from app.db import tx

    with tx() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", (bucket,))
        conn.execute(
            """
            DELETE FROM auth_attempts
            WHERE bucket = %s AND attempted_at < now() - (%s * interval '1 second')
            """,
            (bucket, window_seconds),
        )
        count = conn.execute(
            """
            SELECT count(*) AS n FROM auth_attempts
            WHERE bucket = %s AND attempted_at >= now() - (%s * interval '1 second')
            """,
            (bucket, window_seconds),
        ).fetchone()["n"]
        if count >= limit:
            raise AppError(429, "Too many requests. Wait a moment and try again.")
        conn.execute("INSERT INTO auth_attempts (bucket) VALUES (%s)", (bucket,))


def hit(key: str, limit: int, window_seconds: int) -> None:
    now = time.monotonic()
    bucket = _hits[key]
    while bucket and now - bucket[0] > window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        raise AppError(429, "Too many requests. Wait a moment and try again.")
    bucket.append(now)
