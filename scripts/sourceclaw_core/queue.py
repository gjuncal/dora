"""sourceclaw_core.queue - fetch_queue operations (section 9.3/9.4).

`fetch_queue.state` tracks the fetch attempt itself (pending/fetching/done/failed/
blocked_robots/rate_limited) — distinct from the source-level status machine in
registry.py, so a blocked/rate-limited fetch doesn't corrupt the source's status.
"""
import time
import uuid

from . import db

BACKOFF_BASE_SECONDS = 30


def _now() -> float:
    return time.time()


def enqueue(source_id: str, url: str, priority: int = 0) -> dict:
    with db.connect() as conn:
        existing = conn.execute(
            "SELECT id FROM fetch_queue WHERE source_id = ? AND url = ? AND state != 'done'",
            (source_id, url),
        ).fetchone()
        if existing is not None:
            columns = db.table_columns(conn, "fetch_queue")
            return db.row_to_dict(
                conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (existing[0],)).fetchone(),
                columns,
            )
        now = _now()
        queue_id = uuid.uuid4().hex[:16]
        conn.execute(
            "INSERT INTO fetch_queue(id, source_id, url, priority, attempts, next_attempt_at, "
            "state, error, created_at, updated_at) VALUES (?, ?, ?, ?, 0, ?, 'pending', NULL, ?, ?)",
            (queue_id, source_id, url, priority, now, now, now),
        )
        conn.commit()
        columns = db.table_columns(conn, "fetch_queue")
        return db.row_to_dict(
            conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (queue_id,)).fetchone(),
            columns,
        )


def next_pending(limit: int = 1) -> list[dict]:
    with db.connect() as conn:
        columns = db.table_columns(conn, "fetch_queue")
        rows = conn.execute(
            "SELECT * FROM fetch_queue WHERE state = 'pending' AND next_attempt_at <= ? "
            "ORDER BY priority DESC, created_at ASC LIMIT ?",
            (_now(), limit),
        ).fetchall()
        return [db.row_to_dict(r, columns) for r in rows]


def _set_state(queue_id: str, state: str, error: str | None = None, next_attempt_at: float | None = None) -> dict:
    with db.connect() as conn:
        columns = db.table_columns(conn, "fetch_queue")
        row = conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (queue_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown queue id: {queue_id}"}
        conn.execute(
            "UPDATE fetch_queue SET state = ?, error = ?, next_attempt_at = COALESCE(?, next_attempt_at), "
            "updated_at = ? WHERE id = ?",
            (state, error, next_attempt_at, _now(), queue_id),
        )
        conn.commit()
        return db.row_to_dict(
            conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (queue_id,)).fetchone(),
            columns,
        )


def mark_fetching(queue_id: str) -> dict:
    return _set_state(queue_id, "fetching")


def mark_done(queue_id: str) -> dict:
    return _set_state(queue_id, "done")


def mark_blocked_robots(queue_id: str, reason: str = "robots.txt disallow") -> dict:
    return _set_state(queue_id, "blocked_robots", error=reason)


def mark_rate_limited(queue_id: str, retry_after_seconds: float) -> dict:
    return _set_state(queue_id, "rate_limited", error="rate limited", next_attempt_at=_now() + retry_after_seconds)


def mark_failed(queue_id: str, error: str) -> dict:
    with db.connect() as conn:
        columns = db.table_columns(conn, "fetch_queue")
        row = conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (queue_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown queue id: {queue_id}"}
        current = db.row_to_dict(row, columns)
        attempts = int(current["attempts"]) + 1
        if attempts >= db.MAX_QUEUE_ATTEMPTS:
            conn.execute(
                "UPDATE fetch_queue SET state = 'failed', attempts = ?, error = ?, updated_at = ? WHERE id = ?",
                (attempts, error, _now(), queue_id),
            )
        else:
            backoff = BACKOFF_BASE_SECONDS * (2 ** (attempts - 1))
            conn.execute(
                "UPDATE fetch_queue SET state = 'pending', attempts = ?, error = ?, "
                "next_attempt_at = ?, updated_at = ? WHERE id = ?",
                (attempts, error, _now() + backoff, _now(), queue_id),
            )
        conn.commit()
        return db.row_to_dict(
            conn.execute("SELECT * FROM fetch_queue WHERE id = ?", (queue_id,)).fetchone(),
            columns,
        )


def counts_by_state() -> dict:
    with db.connect() as conn:
        rows = conn.execute("SELECT state, COUNT(*) FROM fetch_queue GROUP BY state").fetchall()
        return {state: count for state, count in rows}
