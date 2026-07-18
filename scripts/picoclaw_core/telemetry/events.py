from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Sequence
from typing import Any


TelemetryRow = tuple[float, str, int, str, int, int, int | None]


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS request_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp REAL NOT NULL,
            session_id TEXT,
            tier INTEGER NOT NULL,
            model TEXT NOT NULL,
            latency_ms INTEGER NOT NULL,
            success INTEGER NOT NULL
        )
        """
    )
    try:
        conn.execute("ALTER TABLE request_telemetry ADD COLUMN loop_limit INTEGER")
    except sqlite3.OperationalError:
        pass  # column already exists (older db reopened)
    return conn


def log_request(
    *,
    db_path: str,
    jsonl_path: str,
    session_id: str | None,
    tier: int,
    model: str,
    latency_ms: int,
    success: bool,
    loop_limit: bool | None = None,
) -> None:
    payload = {
        "timestamp": time.time(),
        "session_id": session_id or "",
        "tier": int(tier),
        "model": model,
        "latency_ms": int(latency_ms),
        "success": bool(success),
        "loop_limit": None if loop_limit is None else bool(loop_limit),
    }
    try:
        with connect(db_path) as conn:
            conn.execute(
                """
                INSERT INTO request_telemetry(timestamp, session_id, tier, model, latency_ms, success, loop_limit)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["timestamp"],
                    payload["session_id"],
                    payload["tier"],
                    payload["model"],
                    payload["latency_ms"],
                    1 if payload["success"] else 0,
                    None if payload["loop_limit"] is None else (1 if payload["loop_limit"] else 0),
                ),
            )
            conn.commit()
            return
    except Exception:
        pass

    try:
        os.makedirs(os.path.dirname(jsonl_path), exist_ok=True)
        with open(jsonl_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
    except Exception:
        pass


def provider_attempt_payload(
    *,
    session_id: str | None,
    provider: str,
    model: str,
    latency_ms: int,
    success: bool,
    failure_code: str = "",
    failure_reason: str = "",
    attempt_index: int = 0,
    model_profile: str = "",
    estimated_cost_usd: float | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    fallback_from: str = "",
    route_reason: str = "",
) -> dict:
    payload = {
        "timestamp": time.time(),
        "session_id": session_id or "",
        "provider": provider,
        "model": model,
        "latency_ms": int(latency_ms),
        "success": bool(success),
        "failure_code": str(failure_code or ""),
        "failure_reason": str(failure_reason or ""),
        "attempt_index": int(attempt_index),
    }
    if model_profile:
        payload["model_profile"] = str(model_profile)
    if estimated_cost_usd is not None:
        payload["estimated_cost_usd"] = float(estimated_cost_usd)
    if tokens_in is not None:
        payload["tokens_in"] = int(tokens_in)
    if tokens_out is not None:
        payload["tokens_out"] = int(tokens_out)
    if fallback_from:
        payload["fallback_from"] = str(fallback_from)
    if route_reason:
        payload["route_reason"] = str(route_reason)
    return payload


def log_provider_attempt(
    *,
    jsonl_path: str,
    session_id: str | None,
    provider: str,
    model: str,
    latency_ms: int,
    success: bool,
    failure_code: str = "",
    failure_reason: str = "",
    attempt_index: int = 0,
    model_profile: str = "",
    estimated_cost_usd: float | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    fallback_from: str = "",
    route_reason: str = "",
) -> None:
    payload = provider_attempt_payload(
        session_id=session_id,
        provider=provider,
        model=model,
        latency_ms=latency_ms,
        success=success,
        failure_code=failure_code,
        failure_reason=failure_reason,
        attempt_index=attempt_index,
        model_profile=model_profile,
        estimated_cost_usd=estimated_cost_usd,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        fallback_from=fallback_from,
        route_reason=route_reason,
    )
    try:
        os.makedirs(os.path.dirname(jsonl_path), exist_ok=True)
        with open(jsonl_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
    except Exception:
        pass


def _empty_summary(backend: str) -> dict[str, Any]:
    return {
        "backend": backend,
        "total_requests": 0,
        "success_rate": 0.0,
        "avg_latency_ms": 0,
        "p95_latency_ms": 0,
        "by_tier": {},
        "records": [],
    }


def _load_jsonl_rows(jsonl_path: str, limit: int) -> list[TelemetryRow]:
    loaded: list[TelemetryRow] = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
                loop_limit = ev.get("loop_limit")
                loaded.append(
                    (
                        float(ev.get("timestamp", 0)),
                        str(ev.get("session_id", "")),
                        int(ev.get("tier", -1)),
                        str(ev.get("model", "")),
                        int(ev.get("latency_ms", 0)),
                        1 if bool(ev.get("success", False)) else 0,
                        None if loop_limit is None else (1 if bool(loop_limit) else 0),
                    )
                )
            except Exception:
                pass
    return list(reversed(loaded))[: int(limit)]


def summarize_rows(rows: Sequence[TelemetryRow], backend: str) -> dict[str, Any]:
    if not rows:
        return _empty_summary(backend)

    total = len(rows)
    success_count = sum(1 for r in rows if r[5] == 1)
    success_rate = round((success_count / total) * 100.0, 2)
    latencies = sorted(int(r[4]) for r in rows)
    avg_latency = int(sum(latencies) / total)
    p95_index = min(total - 1, int(total * 0.95))
    p95 = latencies[p95_index]
    by_tier: dict[str, int] = {}
    for row in rows:
        key = str(row[2])
        by_tier[key] = by_tier.get(key, 0) + 1

    records = [
        {
            "timestamp": r[0],
            "session_id": r[1],
            "tier": r[2],
            "model": r[3],
            "latency_ms": r[4],
            "success": bool(r[5]),
        }
        for r in rows[:20]
    ]
    return {
        "backend": backend,
        "total_requests": total,
        "success_rate": success_rate,
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95,
        "by_tier": by_tier,
        "records": records,
    }


def summarize_by_model(rows: Sequence[TelemetryRow]) -> dict[str, Any]:
    """WP-30: per-model latency + loop_limit_reached rate, so consolidating models is a data
    decision. WP-33: rows carry an explicit `loop_limit` column (index 6) written by `chat()`'s
    tier-3 telemetry call. When it's non-NULL, it IS the ground truth. For legacy rows written
    before WP-33 (loop_limit is NULL), fall back to the old heuristic: `success=False` on a
    tier-3 request was logged exactly when the agentic loop hit `max_tool_iterations` without a
    final answer, so `1 - success_rate` approximates the loop_limit_reached rate (but conflates
    it with any other failure, e.g. a network error).
    """
    by_model: dict[str, list[TelemetryRow]] = {}
    for row in rows:
        by_model.setdefault(str(row[3]), []).append(row)

    result: dict[str, Any] = {}
    for model, model_rows in by_model.items():
        total = len(model_rows)
        latencies = sorted(int(r[4]) for r in model_rows)
        loop_limit_count = sum(
            1 for r in model_rows if (r[6] if len(r) > 6 and r[6] is not None else (r[5] == 0))
        )
        p50_idx = min(total - 1, int(total * 0.50))
        p95_idx = min(total - 1, int(total * 0.95))
        result[model] = {
            "total_requests": total,
            "loop_limit_reached_count": loop_limit_count,
            "loop_limit_reached_rate": round(loop_limit_count / total, 4) if total else 0.0,
            "latency_p50_ms": latencies[p50_idx] if latencies else 0,
            "latency_p95_ms": latencies[p95_idx] if latencies else 0,
        }
    return result


def by_model_markdown(by_model: dict[str, Any]) -> str:
    lines = [
        "# Telemetry by Model",
        "",
        "Real request_telemetry data (WP-30). `loop_limit_reached_rate` is `1 - success_rate` for "
        "tier-3 requests, since `chat()` logs `success=False` exactly when the agentic loop hit "
        "`max_tool_iterations` without a final answer.",
        "",
        "| Model | Requests | Loop-limit rate | p50 latency (ms) | p95 latency (ms) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for model, stats in sorted(by_model.items(), key=lambda kv: -kv[1]["total_requests"]):
        lines.append(
            f"| `{model}` | {stats['total_requests']} | {stats['loop_limit_reached_rate']:.1%} "
            f"| {stats['latency_p50_ms']} | {stats['latency_p95_ms']} |"
        )
    return "\n".join(lines) + "\n"


def write_by_model_report(by_model: dict[str, Any], output_path: str) -> dict[str, Any]:
    path_obj = os.path.dirname(output_path)
    if path_obj:
        os.makedirs(path_obj, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(by_model_markdown(by_model))
    return {"written": True, "path": output_path}


def summarize_provider_attempts(events: Sequence[dict]) -> dict[str, Any]:
    total = len(events)
    by_provider: dict[str, dict[str, Any]] = {}
    by_profile: dict[str, int] = {}
    total_cost = 0.0
    fallback_count = 0

    for event in events:
        provider = str(event.get("provider") or "unknown")
        bucket = by_provider.setdefault(
            provider,
            {
                "attempts": 0,
                "successes": 0,
                "failures": 0,
                "avg_latency_ms": 0,
                "failure_codes": {},
                "estimated_cost_usd": 0.0,
                "tokens_in": 0,
                "tokens_out": 0,
                "_latency_total": 0,
            },
        )
        bucket["attempts"] += 1
        success = bool(event.get("success", False))
        if success:
            bucket["successes"] += 1
        else:
            bucket["failures"] += 1
            code = str(event.get("failure_code") or "request_failed")
            bucket["failure_codes"][code] = bucket["failure_codes"].get(code, 0) + 1

        latency = int(event.get("latency_ms") or 0)
        bucket["_latency_total"] += latency
        cost = float(event.get("estimated_cost_usd") or 0.0)
        bucket["estimated_cost_usd"] += cost
        total_cost += cost
        bucket["tokens_in"] += int(event.get("tokens_in") or 0)
        bucket["tokens_out"] += int(event.get("tokens_out") or 0)

        profile = str(event.get("model_profile") or "")
        if profile:
            by_profile[profile] = by_profile.get(profile, 0) + 1
        if event.get("fallback_from"):
            fallback_count += 1

    for bucket in by_provider.values():
        attempts = max(1, int(bucket["attempts"]))
        bucket["avg_latency_ms"] = int(bucket["_latency_total"] / attempts)
        bucket["success_rate"] = round((int(bucket["successes"]) / attempts) * 100.0, 2)
        bucket["estimated_cost_usd"] = round(float(bucket["estimated_cost_usd"]), 8)
        del bucket["_latency_total"]

    return {
        "total_attempts": total,
        "by_provider": by_provider,
        "by_model_profile": by_profile,
        "fallback_count": fallback_count,
        "estimated_cost_usd": round(total_cost, 8),
    }


def _load_provider_attempt_events(jsonl_path: str, limit: int) -> list[dict]:
    events: list[dict] = []
    if not os.path.exists(jsonl_path):
        return []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                event = json.loads(line)
            except Exception:
                continue
            if isinstance(event, dict):
                events.append(event)
    return list(reversed(events))[: int(limit)]


def summary(
    db_path: str,
    jsonl_path: str,
    limit: int = 5000,
    provider_attempts_jsonl_path: str | None = None,
) -> dict[str, Any]:
    rows: list[TelemetryRow] = []
    backend = "sqlite"
    try:
        with connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT timestamp, session_id, tier, model, latency_ms, success, loop_limit
                FROM request_telemetry
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
    except Exception:
        backend = "jsonl"
        if not os.path.exists(jsonl_path):
            return _empty_summary(backend)
        try:
            rows = _load_jsonl_rows(jsonl_path, limit)
        except Exception as e:
            return {"error": str(e), "backend": backend, "total_requests": 0, "records": []}

    result = summarize_rows(rows, backend)
    if provider_attempts_jsonl_path:
        try:
            events = _load_provider_attempt_events(provider_attempts_jsonl_path, limit)
            result["provider_attempts"] = summarize_provider_attempts(events)
        except Exception:
            result["provider_attempts"] = summarize_provider_attempts([])
    return result
