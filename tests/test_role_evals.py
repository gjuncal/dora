"""Tests for WP-30: scripts/picoclaw_core/telemetry/role_evals.py -- the real-model eval harness
logic (case evaluation, suite aggregation, report writing), all driven through a fake `runner` so
these tests stay fast and don't require Ollama or the downloaded models.
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.telemetry.role_evals import (  # type: ignore  # noqa: E402
    ROLE_ENV_VARS,
    evaluate_role_case,
    load_role_eval_cases,
    role_eval_markdown,
    run_role_eval_suite,
    write_role_eval_report,
)


# ── evaluate_role_case ────────────────────────────────────────────────────────

def test_evaluate_role_case_passes_when_expectations_match():
    case = {"id": "x", "expect_tool_calls": False}
    output = {"response": "Paris.", "tool_calls_used": False, "loop_limit_reached": False}
    result = evaluate_role_case(case, output)
    assert result["passed"] is True
    assert result["failures"] == []


def test_evaluate_role_case_fails_on_unexpected_tool_calls():
    case = {"id": "x", "expect_tool_calls": False}
    output = {"response": "ok", "tool_calls_used": True, "loop_limit_reached": False}
    result = evaluate_role_case(case, output)
    assert result["passed"] is False
    assert "expect_tool_calls" in result["failures"][0]


def test_evaluate_role_case_fails_on_loop_limit_reached():
    case = {"id": "x", "expect_no_loop_limit": True}
    output = {"response": "", "tool_calls_used": True, "loop_limit_reached": True}
    result = evaluate_role_case(case, output)
    assert result["passed"] is False
    assert any("loop_limit_reached" in f for f in result["failures"])


def test_evaluate_role_case_fails_on_empty_response():
    case = {"id": "x"}
    output = {"response": "   ", "tool_calls_used": False, "loop_limit_reached": False}
    result = evaluate_role_case(case, output)
    assert result["passed"] is False
    assert "empty response" in result["failures"]


def test_evaluate_role_case_content_check_catches_the_real_hallucination():
    """Reproduces the exact real failure: FableVibes answered 'MXene is a Python ML library'
    instead of describing the 2D material -- expect_contains_any must catch this."""
    case = {"id": "sci_mxene", "expect_contains_any": ["carbide", "nitride", "2d"]}
    output = {
        "response": "MXene is an open-source Python library for machine learning on neural networks.",
        "tool_calls_used": True, "loop_limit_reached": False,
    }
    result = evaluate_role_case(case, output)
    assert result["passed"] is False
    assert "did not contain any of" in result["failures"][0]


def test_evaluate_role_case_content_check_passes_on_correct_answer():
    case = {"id": "sci_mxene", "expect_contains_any": ["carbide", "nitride", "2d"]}
    output = {
        "response": "MXenes are 2D transition metal carbides/nitrides.",
        "tool_calls_used": False, "loop_limit_reached": False,
    }
    result = evaluate_role_case(case, output)
    assert result["passed"] is True


def test_evaluate_role_case_reports_chat_call_error():
    case = {"id": "x"}
    result = evaluate_role_case(case, {"error": "chat subprocess failed"})
    assert result["passed"] is False
    assert "chat call failed" in result["failures"][0]


# ── run_role_eval_suite (fake runner, no real models) ───────────────────────

def test_run_role_eval_suite_aggregates_across_cases_and_models():
    cases = [
        {"id": "c1", "role": "developer", "message": "explain recursion", "expect_tool_calls": False},
        {"id": "c2", "role": "developer", "message": "run git status", "expect_tool_calls": True},
    ]

    def fake_runner(python_exe, script, message, role, env, timeout):
        if "recursion" in message:
            return {"response": "A function calling itself.", "tool_calls_used": False, "loop_limit_reached": False}
        return {"response": "done", "tool_calls_used": True, "loop_limit_reached": False}

    summary = run_role_eval_suite(cases, ["model-a", "model-b"], runner=fake_runner)
    assert set(summary["models"].keys()) == {"model-a", "model-b"}
    for model_summary in summary["models"].values():
        assert model_summary["total"] == 2
        assert model_summary["passed"] == 2
        assert model_summary["failed"] == 0
        assert model_summary["loop_limit_reached_count"] == 0
        assert "latency_p50_ms" in model_summary
        assert "latency_p95_ms" in model_summary


def test_run_role_eval_suite_sets_the_role_env_var_per_case(monkeypatch):
    captured_envs = []
    cases = [{"id": "c1", "role": "material-scientist", "message": "what is a MXene"}]

    def fake_runner(python_exe, script, message, role, env, timeout):
        captured_envs.append(env)
        return {"response": "ok", "tool_calls_used": False, "loop_limit_reached": False}

    run_role_eval_suite(cases, ["candidate-model"], runner=fake_runner)
    assert captured_envs[0][ROLE_ENV_VARS["material-scientist"]] == "candidate-model"


def test_run_role_eval_suite_counts_failed_cases():
    cases = [{"id": "c1", "role": "matue", "message": "x", "expect_tool_calls": True}]

    def fake_runner(python_exe, script, message, role, env, timeout):
        return {"response": "ok", "tool_calls_used": False, "loop_limit_reached": False}

    summary = run_role_eval_suite(cases, ["m"], runner=fake_runner)
    assert summary["models"]["m"]["failed"] == 1
    assert summary["models"]["m"]["passed"] == 0


# ── report writing ───────────────────────────────────────────────────────────

def test_role_eval_markdown_includes_model_sections_and_case_rows():
    summary = {
        "models": {
            "model-a": {
                "total": 1, "passed": 1, "failed": 0, "pass_rate": 1.0,
                "latency_p50_ms": 100.0, "latency_p95_ms": 100.0, "loop_limit_reached_count": 0,
                "results": [{"id": "c1", "passed": True, "failures": []}],
            }
        }
    }
    md = role_eval_markdown(summary)
    assert "model-a" in md
    assert "`c1`" in md
    assert "PASS" in md


def test_write_role_eval_report_writes_file(tmp_path):
    summary = {"models": {"m": {
        "total": 0, "passed": 0, "failed": 0, "pass_rate": 0.0,
        "latency_p50_ms": 0.0, "latency_p95_ms": 0.0, "loop_limit_reached_count": 0, "results": [],
    }}}
    out_path = tmp_path / "report.md"
    result = write_role_eval_report(summary, str(out_path))
    assert result["written"] is True
    assert out_path.is_file()


# ── eval case file itself ────────────────────────────────────────────────────

def test_role_behavior_jsonl_loads_and_covers_every_role():
    cases = load_role_eval_cases(ROOT / "agent" / "evals" / "role_behavior.jsonl")
    assert len(cases) >= 12
    roles = {c["role"] for c in cases}
    assert roles == {"matue", "developer", "material-scientist", "project-manager"}
    for case in cases:
        assert case.get("id")
        assert case.get("message")
        assert case.get("kind") in ("conceptual", "tool_task", "tool_failure_fallback")
