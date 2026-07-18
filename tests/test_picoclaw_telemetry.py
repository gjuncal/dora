from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.telemetry.events import (  # type: ignore  # noqa: E402
    by_model_markdown,
    connect,
    log_request,
    provider_attempt_payload,
    summarize_by_model,
    summarize_provider_attempts,
    summarize_rows,
    summary,
    write_by_model_report,
)


def test_summarize_rows_computes_basic_request_metrics():
    rows = [
        (100.0, "sess_1", 3, "gemma", 100, 1),
        (101.0, "sess_1", 4, "gemini", 300, 0),
        (102.0, "sess_2", 3, "gemma", 200, 1),
    ]

    result = summarize_rows(rows, "sqlite")

    assert result["backend"] == "sqlite"
    assert result["total_requests"] == 3
    assert result["success_rate"] == 66.67
    assert result["avg_latency_ms"] == 200
    assert result["p95_latency_ms"] == 300
    assert result["by_tier"] == {"3": 2, "4": 1}
    assert len(result["records"]) == 3


def test_summarize_rows_handles_empty_input():
    result = summarize_rows([], "jsonl")

    assert result["backend"] == "jsonl"
    assert result["total_requests"] == 0
    assert result["success_rate"] == 0.0
    assert result["records"] == []


def test_log_provider_attempt_accepts_optional_profile_fields():
    row = provider_attempt_payload(
        session_id="sess_1",
        provider="gemini",
        model="gemini-2.5-flash",
        latency_ms=123,
        success=True,
        attempt_index=1,
        model_profile="cheap_agent",
        estimated_cost_usd=0.001,
        tokens_in=42,
        tokens_out=7,
        fallback_from="openrouter",
        route_reason="model_profile",
    )

    assert row["provider"] == "gemini"
    assert row["model_profile"] == "cheap_agent"
    assert row["estimated_cost_usd"] == 0.001
    assert row["tokens_in"] == 42
    assert row["tokens_out"] == 7
    assert row["fallback_from"] == "openrouter"
    assert row["route_reason"] == "model_profile"


def test_summarize_provider_attempts_aggregates_optional_fields():
    events = [
        provider_attempt_payload(
            session_id="sess_1",
            provider="openrouter",
            model="or-model",
            latency_ms=10,
            success=False,
            failure_code="no_api_key",
            model_profile="cheap_agent",
            tokens_in=10,
            tokens_out=0,
            estimated_cost_usd=0.0,
        ),
        provider_attempt_payload(
            session_id="sess_1",
            provider="gemini",
            model="gemini-model",
            latency_ms=20,
            success=True,
            model_profile="cheap_agent",
            fallback_from="openrouter",
            tokens_in=10,
            tokens_out=5,
            estimated_cost_usd=0.002,
        ),
        provider_attempt_payload(
            session_id="sess_2",
            provider="gemini",
            model="gemini-model",
            latency_ms=40,
            success=True,
            tokens_in=3,
            tokens_out=2,
        ),
    ]

    result = summarize_provider_attempts(events)

    assert result["total_attempts"] == 3
    assert result["fallback_count"] == 1
    assert result["estimated_cost_usd"] == 0.002
    assert result["by_model_profile"] == {"cheap_agent": 2}
    assert result["by_provider"]["openrouter"]["failure_codes"] == {"no_api_key": 1}
    assert result["by_provider"]["gemini"]["success_rate"] == 100.0
    assert result["by_provider"]["gemini"]["avg_latency_ms"] == 30
    assert result["by_provider"]["gemini"]["tokens_out"] == 7


# ── WP-30: summarize_by_model ─────────────────────────────────────────────────

def test_summarize_by_model_groups_and_computes_loop_limit_rate():
    rows = [
        (100.0, "s1", 3, "model-a", 100, 1),
        (101.0, "s1", 3, "model-a", 200, 0),  # success=False == loop_limit_reached
        (102.0, "s2", 3, "model-a", 300, 1),
        (103.0, "s3", 3, "model-b", 50, 1),
    ]
    result = summarize_by_model(rows)

    assert result["model-a"]["total_requests"] == 3
    assert result["model-a"]["loop_limit_reached_count"] == 1
    assert result["model-a"]["loop_limit_reached_rate"] == round(1 / 3, 4)
    assert result["model-a"]["latency_p50_ms"] == 200
    assert result["model-b"]["total_requests"] == 1
    assert result["model-b"]["loop_limit_reached_rate"] == 0.0


def test_summarize_by_model_handles_empty_rows():
    assert summarize_by_model([]) == {}


def test_by_model_markdown_includes_every_model_row():
    by_model = {
        "model-a": {"total_requests": 3, "loop_limit_reached_count": 1, "loop_limit_reached_rate": 0.3333,
                    "latency_p50_ms": 200, "latency_p95_ms": 300},
        "model-b": {"total_requests": 1, "loop_limit_reached_count": 0, "loop_limit_reached_rate": 0.0,
                    "latency_p50_ms": 50, "latency_p95_ms": 50},
    }
    md = by_model_markdown(by_model)
    assert "model-a" in md
    assert "model-b" in md
    assert "33.3%" in md


def test_write_by_model_report_writes_file(tmp_path):
    by_model = {"m": {"total_requests": 1, "loop_limit_reached_count": 0, "loop_limit_reached_rate": 0.0,
                       "latency_p50_ms": 10, "latency_p95_ms": 10}}
    out_path = tmp_path / "report.md"
    result = write_by_model_report(by_model, str(out_path))
    assert result["written"] is True
    assert out_path.is_file()


# ── WP-33 item 2: explicit loop_limit column ──────────────────────────────────

def test_summarize_by_model_uses_explicit_loop_limit_when_present():
    # (a) loop_limit=1 with success=0 -> counts as a loop
    rows = [(100.0, "s1", 3, "model-a", 100, 0, 1)]
    result = summarize_by_model(rows)
    assert result["model-a"]["loop_limit_reached_count"] == 1
    assert result["model-a"]["loop_limit_reached_rate"] == 1.0


def test_summarize_by_model_network_failure_is_not_a_loop_limit():
    # (b) success=0 but loop_limit=0 (e.g. a network error) -> must NOT count as a loop
    rows = [(100.0, "s1", 3, "model-a", 100, 0, 0)]
    result = summarize_by_model(rows)
    assert result["model-a"]["loop_limit_reached_count"] == 0
    assert result["model-a"]["loop_limit_reached_rate"] == 0.0


def test_summarize_by_model_falls_back_to_heuristic_for_legacy_null_rows():
    # (c) legacy row with no loop_limit column (6-tuple, pre-WP-33) -> old success==0 heuristic
    rows = [(100.0, "s1", 3, "model-a", 100, 0)]
    result = summarize_by_model(rows)
    assert result["model-a"]["loop_limit_reached_count"] == 1
    assert result["model-a"]["loop_limit_reached_rate"] == 1.0


def test_log_request_persists_and_reads_back_loop_limit(tmp_path):
    db_path = str(tmp_path / "telemetry.db")
    jsonl_path = str(tmp_path / "telemetry.jsonl")

    log_request(
        db_path=db_path, jsonl_path=jsonl_path, session_id="s1",
        tier=3, model="model-a", latency_ms=10, success=False, loop_limit=True,
    )
    log_request(
        db_path=db_path, jsonl_path=jsonl_path, session_id="s2",
        tier=3, model="model-a", latency_ms=20, success=False, loop_limit=False,
    )

    result = summary(db_path, jsonl_path)
    by_model = summarize_by_model([tuple(r) for r in _rows_from_db(db_path)])
    assert by_model["model-a"]["loop_limit_reached_count"] == 1
    assert result["total_requests"] == 2


def test_connect_alter_table_is_idempotent_on_pre_wp33_db(tmp_path):
    db_path = str(tmp_path / "old.db")
    # Simulate a pre-WP-33 database: no loop_limit column yet.
    with connect(db_path) as conn:
        pass
    # Reopening (and reopening again) must not raise even though the column already exists.
    with connect(db_path) as conn:
        pass
    with connect(db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(request_telemetry)")}
    assert "loop_limit" in cols


def _rows_from_db(db_path):
    with connect(db_path) as conn:
        return conn.execute(
            "SELECT timestamp, session_id, tier, model, latency_ms, success, loop_limit "
            "FROM request_telemetry ORDER BY id"
        ).fetchall()
