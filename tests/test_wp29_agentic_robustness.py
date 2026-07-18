"""Tests for WP-29: robustness/latency fixes for the local agentic loop, driven directly by the
real smoke-test failures from 2026-07-04 (see toneclaw_ollama_models memory / plan section 0.4):
tool spam from sending every role every tool, a 10-iteration loop against dead sidecars with no
fallback to the model's own knowledge, and an oversized fs_scan payload.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


# ── per-role tool schema filtering ───────────────────────────────────────────

def test_load_tool_schemas_filters_by_role():
    developer_tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("developer")}
    matue_tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("matue")}

    assert "apply_patch" in developer_tools
    assert "apply_patch" not in matue_tools
    assert "git_commit" in developer_tools
    assert "email_send" not in developer_tools  # project-manager territory, not developer


def test_load_tool_schemas_project_manager_gets_task_and_email_tools():
    tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("project-manager")}
    assert {"task_update", "project_report", "email_draft", "email_send"} <= tools
    assert "apply_patch" not in tools
    assert "fs_apply" not in tools


def test_load_tool_schemas_unknown_role_gets_everything():
    all_tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("some-future-role")}
    developer_tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("developer")}
    assert developer_tools < all_tools  # role filtering actually narrows things down
    assert "email_send" in all_tools
    assert "apply_patch" in all_tools


def test_load_tool_schemas_cuts_prefill_meaningfully():
    # Not a token count (that needs the model's tokenizer), but a proxy: the filtered schema for
    # a role should be a real fraction smaller than sending every tool to every role.
    all_tools = picoclaw._load_tool_schemas("some-future-role")
    matue_tools = picoclaw._load_tool_schemas("matue")
    assert len(matue_tools) < len(all_tools) * 0.5


# ── health-gating ────────────────────────────────────────────────────────────

def test_tool_healthy_defaults_true_for_tools_without_a_checker():
    assert picoclaw._tool_healthy("file_read") is True


def test_unhealthy_web_search_and_rag_search_are_excluded_from_schema(monkeypatch):
    picoclaw._TOOL_HEALTH_CACHE.clear()
    monkeypatch.setitem(picoclaw._TOOL_HEALTH_CHECKERS, "web_search", lambda: False)
    monkeypatch.setitem(picoclaw._TOOL_HEALTH_CHECKERS, "rag_search", lambda: False)

    tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("material-scientist")}
    assert "web_search" not in tools
    assert "rag_search" not in tools
    picoclaw._TOOL_HEALTH_CACHE.clear()


def test_healthy_checker_keeps_tool_in_schema(monkeypatch):
    picoclaw._TOOL_HEALTH_CACHE.clear()
    monkeypatch.setitem(picoclaw._TOOL_HEALTH_CHECKERS, "web_search", lambda: True)

    tools = {t["function"]["name"] for t in picoclaw._load_tool_schemas("matue")}
    assert "web_search" in tools
    picoclaw._TOOL_HEALTH_CACHE.clear()


def test_tool_health_result_is_cached_within_ttl(monkeypatch):
    picoclaw._TOOL_HEALTH_CACHE.clear()
    calls = []

    def flaky_check():
        calls.append(1)
        return False

    monkeypatch.setitem(picoclaw._TOOL_HEALTH_CHECKERS, "web_search", flaky_check)
    picoclaw._tool_healthy("web_search")
    picoclaw._tool_healthy("web_search")
    picoclaw._tool_healthy("web_search")
    assert len(calls) == 1  # cached, not re-checked every call
    picoclaw._TOOL_HEALTH_CACHE.clear()


# ── case-insensitive tool-arg key normalization ──────────────────────────────

def test_normalize_tool_args_lowercases_keys():
    assert picoclaw._normalize_tool_args({"Pattern": "TODO", "Max_Results": 5}) == {
        "pattern": "TODO", "max_results": 5,
    }


def test_normalize_tool_args_handles_non_dict_input():
    assert picoclaw._normalize_tool_args("not a dict") == {}
    assert picoclaw._normalize_tool_args(None) == {}


def test_parse_tool_calls_from_chunk_normalizes_miscased_keys():
    parsed = picoclaw._parse_tool_calls_from_chunk(
        [{"function": {"name": "repo_search", "arguments": {"Pattern": "TODO"}}}]
    )
    assert parsed == [{"name": "repo_search", "args": {"pattern": "TODO"}}]


# ── circuit breaker: consecutive tool failures force a direct answer ────────

def test_circuit_breaker_disables_tools_after_consecutive_failures(monkeypatch):
    """Reproduces the real material-scientist failure: web_search/rag_search kept failing and
    the model looped for all 10 iterations without ever answering. After
    max_consecutive_tool_failures failures, the loop must stop sending tools and inject a
    directive telling the model to answer from its own knowledge.
    """
    monkeypatch.setattr(picoclaw, "_load_openclaw_tiers", lambda: {})
    monkeypatch.setattr(
        picoclaw, "_choose_initial_local_model",
        lambda role, complexity_score, openclaw_tiers, message: ("gemma4:e4b", "B"),
    )
    monkeypatch.setattr(picoclaw, "_load_tool_schemas", lambda role: [{"type": "function", "function": {"name": "web_search"}}])
    monkeypatch.setattr(
        picoclaw, "_load_loop_limits",
        lambda: {
            "max_tool_iterations": 10, "max_tools_per_iteration": 5, "tool_timeout_seconds": 30,
            "max_consecutive_tool_failures": 3,
        },
    )
    monkeypatch.setattr(picoclaw, "_telemetry_log_request", lambda **_kwargs: None)
    monkeypatch.setattr(
        picoclaw, "execute_tool_call",
        lambda name, args, role, iteration=1, permission_profile=None: {
            "output": {"error": "SearXNG unreachable"}, "success": False, "blocked": False, "denied": False,
        },
    )
    monkeypatch.setattr(picoclaw, "_build_messages", lambda role, message, session_id: [{"role": "user", "content": message}])
    monkeypatch.setattr(
        picoclaw, "_build_tool_followup_message",
        lambda **kwargs: kwargs.get("original_message", ""),
    )

    calls = []

    def fake_chat_once(messages, model, tool_schemas, timeout_seconds, options=None):
        calls.append(tool_schemas)
        if len(calls) <= 3:
            # keep retrying the broken tool for the first 3 turns
            return {"content": "", "tool_calls": [{"name": "web_search", "args": {"query": "MXene"}}]}
        # once the breaker has tripped, tools should be empty and the model finally answers
        return {"content": "MXenes are 2D transition metal carbides/nitrides.", "tool_calls": []}

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", fake_chat_once)

    result = picoclaw.chat("what is a MXene?", "material-scientist", stream=False, persist=False)

    assert result is not None
    assert "MXene" in result["response"]
    assert not result.get("loop_limit_reached")
    # calls[0..2] happened with tools still enabled (non-empty schema); the 4th call (index 3)
    # must have gone out with an empty tool list once the breaker tripped.
    assert calls[0]
    assert calls[3] == []


def test_circuit_breaker_resets_on_a_successful_tool_call(monkeypatch):
    monkeypatch.setattr(picoclaw, "_load_openclaw_tiers", lambda: {})
    monkeypatch.setattr(
        picoclaw, "_choose_initial_local_model",
        lambda role, complexity_score, openclaw_tiers, message: ("gemma4:e4b", "B"),
    )
    monkeypatch.setattr(picoclaw, "_load_tool_schemas", lambda role: [{"type": "function", "function": {"name": "file_read"}}])
    monkeypatch.setattr(
        picoclaw, "_load_loop_limits",
        lambda: {
            "max_tool_iterations": 10, "max_tools_per_iteration": 5, "tool_timeout_seconds": 30,
            "max_consecutive_tool_failures": 2,
        },
    )
    monkeypatch.setattr(picoclaw, "_telemetry_log_request", lambda **_kwargs: None)
    monkeypatch.setattr(picoclaw, "_build_messages", lambda role, message, session_id: [{"role": "user", "content": message}])
    monkeypatch.setattr(
        picoclaw, "_build_tool_followup_message",
        lambda **kwargs: kwargs.get("original_message", ""),
    )

    outcomes = iter([False, True, False, False])  # fail, succeed (resets), fail, fail -> trips at 4th call

    def fake_execute(name, args, role, iteration=1, permission_profile=None):
        ok = next(outcomes, False)
        return {"output": {"ok": ok}, "success": ok, "blocked": False, "denied": False}

    monkeypatch.setattr(picoclaw, "execute_tool_call", fake_execute)

    calls = []

    def fake_chat_once(messages, model, tool_schemas, timeout_seconds, options=None):
        calls.append(tool_schemas)
        if len(calls) <= 4:
            return {"content": "", "tool_calls": [{"name": "file_read", "args": {"path": "x"}}]}
        return {"content": "done", "tool_calls": []}

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", fake_chat_once)

    result = picoclaw.chat("read a file please", "developer", stream=False, persist=False)
    assert result is not None
    # The reset after the 2nd (successful) call means the breaker only trips after calls 3+4 fail
    # in a row, not after call 1 alone -- so call index 4 (5th call) is the first with tools off.
    assert calls[0]
    assert calls[4] == []


def test_circuit_breaker_ignores_text_based_tool_call_after_tripping(monkeypatch):
    """Real-world gap found in manual testing: even with an empty official `tools` schema, a
    model that was taught the <<TOOL_CALL>> text syntax in its system prompt can still emit one
    as plain text. Once the breaker has tripped, any such attempt (complete or truncated) must be
    ignored and stripped rather than executed or leaked to the user as raw markup.
    """
    monkeypatch.setattr(picoclaw, "_load_openclaw_tiers", lambda: {})
    monkeypatch.setattr(
        picoclaw, "_choose_initial_local_model",
        lambda role, complexity_score, openclaw_tiers, message: ("gemma4:e4b", "B"),
    )
    monkeypatch.setattr(picoclaw, "_load_tool_schemas", lambda role: [{"type": "function", "function": {"name": "web_fetch"}}])
    monkeypatch.setattr(
        picoclaw, "_load_loop_limits",
        lambda: {
            "max_tool_iterations": 10, "max_tools_per_iteration": 5, "tool_timeout_seconds": 30,
            "max_consecutive_tool_failures": 2,
        },
    )
    monkeypatch.setattr(picoclaw, "_telemetry_log_request", lambda **_kwargs: None)
    monkeypatch.setattr(picoclaw, "_build_messages", lambda role, message, session_id: [{"role": "user", "content": message}])
    monkeypatch.setattr(
        picoclaw, "_build_tool_followup_message",
        lambda **kwargs: kwargs.get("original_message", ""),
    )
    monkeypatch.setattr(
        picoclaw, "execute_tool_call",
        lambda name, args, role, iteration=1, permission_profile=None: {
            "output": {"error": "404"}, "success": False, "blocked": False, "denied": False,
        },
    )

    calls = []

    def fake_chat_once(messages, model, tool_schemas, timeout_seconds, options=None):
        calls.append(tool_schemas)
        if len(calls) <= 2:
            return {"content": "", "tool_calls": [{"name": "web_fetch", "args": {"url": "https://example.com"}}]}
        # breaker has tripped by now (tool_schemas is []) -- model still tries a text-based
        # tool call, truncated with no closing tag, exactly like the real failure observed.
        return {"content": "MXenes are 2D carbides.\n\n<<TOOL_CALL>>\n{\"action\": \"web_search\"", "tool_calls": []}

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", fake_chat_once)

    result = picoclaw.chat("what is a MXene?", "material-scientist", stream=False, persist=False)

    assert result is not None
    assert calls[2] == []  # breaker tripped: 3rd call went out with no tools
    assert "MXenes are 2D carbides." in result["response"]
    assert "<<TOOL_CALL>>" not in result["response"]
