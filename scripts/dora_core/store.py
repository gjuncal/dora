from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from .contracts import DoraApproval, DoraEvent, DoraJob, DoraNode, DoraRouterDecision
from .tasks import DoraTask


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  source TEXT NOT NULL,
  intent TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  type TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  status TEXT NOT NULL,
  action TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT PRIMARY KEY,
  role TEXT NOT NULL,
  status TEXT NOT NULL,
  payload TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS router_decisions (
  job_id TEXT PRIMARY KEY,
  target TEXT NOT NULL,
  node_id TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS gateway_state (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  project TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


class DoraStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def _init(self) -> None:
        with self._connect() as con:
            con.executescript(SCHEMA)

    def save_job(self, job: DoraJob) -> None:
        payload = json.dumps(job.to_dict(), ensure_ascii=False)
        now = _now_ms()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO jobs (id, status, source, intent, payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  status=excluded.status,
                  source=excluded.source,
                  intent=excluded.intent,
                  payload=excluded.payload,
                  updated_at=excluded.updated_at
                """,
                (job.id, job.status, job.source, job.intent, payload, job.created_at, now),
            )

    def get_job(self, job_id: str) -> DoraJob | None:
        with self._connect() as con:
            row = con.execute("SELECT payload FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        return DoraJob.from_dict(json.loads(row["payload"]))

    def list_jobs(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT payload FROM jobs"
        params: list[Any] = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as con:
            rows = con.execute(query, params).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def count_jobs_by_status(self) -> dict[str, int]:
        with self._connect() as con:
            rows = con.execute("SELECT status, COUNT(*) AS count FROM jobs GROUP BY status").fetchall()
        return {str(row["status"]): int(row["count"]) for row in rows}

    def next_queued_job(self) -> DoraJob | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT payload FROM jobs WHERE status = ? ORDER BY created_at ASC LIMIT 1",
                ("queued",),
            ).fetchone()
        if row is None:
            return None
        return DoraJob.from_dict(json.loads(row["payload"]))

    def claim_next_queued_job(self, target_status: str = "running") -> DoraJob | None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT id, payload FROM jobs WHERE status = ? ORDER BY created_at ASC LIMIT 1",
                ("queued",),
            ).fetchone()
            if row is None:
                con.commit()
                return None
            job = DoraJob.from_dict(json.loads(row["payload"]))
            job.status = target_status  # type: ignore[assignment]
            now = _now_ms()
            updated = con.execute(
                """
                UPDATE jobs
                SET status = ?, payload = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (target_status, json.dumps(job.to_dict(), ensure_ascii=False), now, row["id"], "queued"),
            ).rowcount
            con.commit()
        return job if updated == 1 else None

    def next_queued_job_for_target(self, target: str) -> DoraJob | None:
        with self._connect() as con:
            row = con.execute(
                """
                SELECT j.payload
                FROM jobs j
                JOIN router_decisions d ON d.job_id = j.id
                WHERE j.status = ? AND d.target = ?
                ORDER BY j.created_at ASC
                LIMIT 1
                """,
                ("queued", target),
            ).fetchone()
        if row is None:
            return None
        return DoraJob.from_dict(json.loads(row["payload"]))

    def claim_next_queued_job_for_target(self, target: str, target_status: str = "running") -> DoraJob | None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                """
                SELECT j.id, j.payload
                FROM jobs j
                JOIN router_decisions d ON d.job_id = j.id
                WHERE j.status = ? AND d.target = ?
                ORDER BY j.created_at ASC
                LIMIT 1
                """,
                ("queued", target),
            ).fetchone()
            if row is None:
                con.commit()
                return None
            job = DoraJob.from_dict(json.loads(row["payload"]))
            job.status = target_status  # type: ignore[assignment]
            now = _now_ms()
            updated = con.execute(
                """
                UPDATE jobs
                SET status = ?, payload = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (target_status, json.dumps(job.to_dict(), ensure_ascii=False), now, row["id"], "queued"),
            ).rowcount
            con.commit()
        return job if updated == 1 else None

    def update_job_status(self, job_id: str, status: str) -> None:
        job = self.get_job(job_id)
        if job is None:
            return
        job.status = status  # type: ignore[assignment]
        self.save_job(job)

    def record_job_failure(self, job_id: str, reason: str, *, max_retries: int = 0) -> tuple[DoraJob | None, bool]:
        job = self.get_job(job_id)
        if job is None:
            return None, False
        retry_count = int(job.metadata.get("retry_count") or 0) + 1
        job.metadata["retry_count"] = retry_count
        job.metadata["failure_reason"] = reason
        job.metadata["last_failure_at"] = _now_ms()
        should_retry = retry_count <= max(0, max_retries)
        job.status = "queued" if should_retry else "failed"  # type: ignore[assignment]
        self.save_job(job)
        return job, should_retry

    def cancel_job(self, job_id: str, reason: str = "") -> DoraJob | None:
        job = self.get_job(job_id)
        if job is None:
            return None
        job.status = "canceled"  # type: ignore[assignment]
        if reason:
            job.metadata["canceled_reason"] = reason
            job.metadata["canceled_at"] = _now_ms()
        self.save_job(job)
        return job

    def retry_job(self, job_id: str, *, clear_failure: bool = True) -> DoraJob | None:
        job = self.get_job(job_id)
        if job is None:
            return None
        job.status = "queued"  # type: ignore[assignment]
        if clear_failure:
            job.metadata.pop("failure_reason", None)
            job.metadata.pop("last_failure_at", None)
        self.save_job(job)
        return job

    def claim_job(self, job_id: str, target_status: str = "running") -> DoraJob | None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM jobs WHERE id = ? AND status = ?", (job_id, "queued")).fetchone()
            if row is None:
                con.commit()
                return None
            job = DoraJob.from_dict(json.loads(row["payload"]))
            job.status = target_status  # type: ignore[assignment]
            updated = con.execute(
                """
                UPDATE jobs
                SET status = ?, payload = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (target_status, json.dumps(job.to_dict(), ensure_ascii=False), _now_ms(), job_id, "queued"),
            ).rowcount
            con.commit()
        return job if updated == 1 else None

    def save_event(self, event: DoraEvent) -> None:
        payload = json.dumps(event.to_dict(), ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO events (id, job_id, type, payload, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event.id, event.job_id, event.type, payload, event.timestamp),
            )

    def list_events(self, job_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT payload FROM events WHERE job_id = ? ORDER BY created_at ASC LIMIT ?",
                (job_id, limit),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def save_approval(self, approval: DoraApproval) -> None:
        payload = json.dumps(approval.to_dict(), ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO approvals (id, job_id, status, action, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (approval.id, approval.job_id, approval.status, approval.action, payload, approval.requested_at),
            )

    def get_approval(self, approval_id: str) -> DoraApproval | None:
        with self._connect() as con:
            row = con.execute("SELECT payload FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if row is None:
            return None
        return DoraApproval.from_dict(json.loads(row["payload"]))

    def list_approvals(self, status: str | None = None, job_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT payload FROM approvals"
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if job_id:
            clauses.append("job_id = ?")
            params.append(job_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as con:
            rows = con.execute(query, params).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def update_approval_status(self, approval_id: str, status: str, reason: str = "") -> DoraApproval | None:
        approval = self.get_approval(approval_id)
        if approval is None:
            return None
        approval.status = status  # type: ignore[assignment]
        approval.reason = reason
        self.save_approval(approval)
        return approval

    def save_node(self, node: DoraNode) -> None:
        now = _now_ms()
        if node.status in {"online", "busy"}:
            node.last_heartbeat = now
        else:
            node.last_heartbeat = node.last_heartbeat or now
        payload = json.dumps(node.to_dict(), ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO nodes (id, role, status, payload, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  role=excluded.role,
                  status=excluded.status,
                  payload=excluded.payload,
                  updated_at=excluded.updated_at
                """,
                (node.node_id, node.role, node.status, payload, now),
            )

    def list_nodes(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("SELECT payload FROM nodes ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def delete_node(self, node_id: str) -> bool:
        with self._connect() as con:
            deleted = con.execute("DELETE FROM nodes WHERE id = ?", (node_id,)).rowcount
        return deleted > 0

    def save_router_decision(self, decision: DoraRouterDecision) -> None:
        payload = json.dumps(decision.to_dict(), ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO router_decisions (job_id, target, node_id, payload, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (decision.job_id, decision.target, decision.node_id, payload, _now_ms()),
            )

    def latest_router_decision(self) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT payload FROM router_decisions ORDER BY created_at DESC LIMIT 1").fetchone()
        if row is None:
            return None
        return json.loads(row["payload"])

    def set_state(self, key: str, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO gateway_state (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                  value=excluded.value,
                  updated_at=excluded.updated_at
                """,
                (key, payload, _now_ms()),
            )

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._connect() as con:
            row = con.execute("SELECT value FROM gateway_state WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        return json.loads(row["value"])

    # ── WP-05: tasks (goal -> ordered steps, checkpointed for resume) ──

    def save_task(self, task: DoraTask) -> None:
        payload = json.dumps(task.to_dict(), ensure_ascii=False)
        now = _now_ms()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO tasks (id, status, project, payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  status=excluded.status,
                  project=excluded.project,
                  payload=excluded.payload,
                  updated_at=excluded.updated_at
                """,
                (task.id, task.status, task.project, payload, task.created_at, now),
            )

    def get_task(self, task_id: str) -> DoraTask | None:
        with self._connect() as con:
            row = con.execute("SELECT payload FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        return DoraTask.from_dict(json.loads(row["payload"]))

    def list_tasks(self, status: str | None = None, project: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT payload FROM tasks"
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if project:
            clauses.append("project = ?")
            params.append(project)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as con:
            rows = con.execute(query, params).fetchall()
        return [json.loads(row["payload"]) for row in rows]
