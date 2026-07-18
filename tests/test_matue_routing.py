"""Tests for WP-28 (matue router persona): heuristic/LLM routing and chat() wiring."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


# ── role registration ────────────────────────────────────────────────────────

def test_matue_is_registered_in_all_role_maps():
    assert "matue" in picoclaw.ROLE_MODELS
    assert "matue" in picoclaw.ROLE_PREAMBLES
    assert "matue" in picoclaw.ROLE_HISTORY_LIMITS
    assert picoclaw._load_openclaw_agent_default_tiers().get("matue") == "A"


def test_matue_prompt_file_exists_and_loads():
    prompt = picoclaw._load_system_prompt("matue")
    assert "matue" in prompt.lower()


# ── heuristic keyword routing ───────────────────────────────────────────────

def test_heuristic_route_detects_developer_keywords():
    assert picoclaw._heuristic_route("tem um bug nessa função em python, pode ajudar a debugar?") == "developer"


def test_heuristic_route_detects_material_scientist_keywords():
    assert picoclaw._heuristic_route("preciso simular a adsorcao de PFOA no MXene via DFT") == "material-scientist"


def test_heuristic_route_detects_project_manager_keywords():
    assert picoclaw._heuristic_route("qual o prazo da proxima sprint no kanban do projeto?") == "project-manager"


def test_heuristic_route_returns_none_when_no_signal():
    assert picoclaw._heuristic_route("oi, tudo bem? como foi seu dia?") is None


def test_heuristic_route_returns_none_on_tie():
    # One developer keyword ("codigo") and one project-manager keyword ("tarefa"): a tie.
    assert picoclaw._heuristic_route("codigo da tarefa") is None


# ── JSON object extraction ───────────────────────────────────────────────────

def test_extract_json_object_parses_valid_object():
    assert picoclaw._extract_json_object('sure, here: {"route": "developer", "reason": "bug"}') == {
        "route": "developer",
        "reason": "bug",
    }


def test_extract_json_object_returns_none_for_garbage():
    assert picoclaw._extract_json_object("no object here") is None
    assert picoclaw._extract_json_object("") is None


# ── classify_route ───────────────────────────────────────────────────────────

def test_classify_route_short_circuits_on_heuristic_without_calling_llm(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("LLM should not be called when the heuristic already matched")

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", boom)
    result = picoclaw.classify_route("me ajuda a refatorar essa classe em typescript")
    assert result["route"] == "developer"


def test_classify_route_without_llm_fallback_defaults_to_matue():
    result = picoclaw.classify_route("oi, tudo bem?", llm_fallback=False)
    assert result["route"] == "matue"


def test_classify_route_uses_llm_when_heuristic_is_ambiguous(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_chat_ollama_once",
        lambda **_k: {"content": '{"route": "material-scientist", "reason": "chemistry question"}'},
    )
    result = picoclaw.classify_route("oi, tudo bem? preciso entender uma coisa")
    assert result["route"] == "material-scientist"
    assert result["reason"] == "chemistry question"


def test_classify_route_falls_back_to_matue_on_malformed_llm_response(monkeypatch):
    monkeypatch.setattr(picoclaw, "_chat_ollama_once", lambda **_k: {"content": "not json at all"})
    result = picoclaw.classify_route("oi, tudo bem? preciso entender uma coisa")
    assert result["route"] == "matue"


def test_classify_route_falls_back_to_matue_on_llm_exception(monkeypatch):
    def boom(**_k):
        raise RuntimeError("ollama offline")

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", boom)
    result = picoclaw.classify_route("oi, tudo bem? preciso entender uma coisa")
    assert result["route"] == "matue"


def test_classify_route_rejects_llm_route_outside_allowed_set(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_chat_ollama_once",
        lambda **_k: {"content": '{"route": "admin", "reason": "nice try"}'},
    )
    result = picoclaw.classify_route("oi, tudo bem? preciso entender uma coisa")
    assert result["route"] == "matue"


# ── chat() wiring ────────────────────────────────────────────────────────────

def _stub_chat_internals(monkeypatch, calls):
    monkeypatch.setattr(picoclaw, "_load_openclaw_tiers", lambda: {})
    monkeypatch.setattr(
        picoclaw, "_choose_initial_local_model",
        lambda role, complexity_score, openclaw_tiers, message: ("gemma4:e4b", "B"),
    )
    monkeypatch.setattr(picoclaw, "_load_tool_schemas", lambda _role: [])
    monkeypatch.setattr(
        picoclaw, "_load_loop_limits",
        lambda: {
            "max_tool_iterations": 3, "max_tools_per_iteration": 5, "tool_timeout_seconds": 30,
            "max_consecutive_tool_failures": 3,
        },
    )
    monkeypatch.setattr(picoclaw, "_telemetry_log_request", lambda **_kwargs: None)

    def fake_build_messages(role, message, session_id):
        calls["build_messages_role"] = role
        return [{"role": "user", "content": message}]

    monkeypatch.setattr(picoclaw, "_build_messages", fake_build_messages)
    monkeypatch.setattr(
        picoclaw, "_chat_ollama_once",
        lambda messages, model, tool_schemas, timeout_seconds, options=None: {"content": "resposta final", "tool_calls": []},
    )


def test_chat_delegates_to_developer_and_emits_routed_event(monkeypatch, capsys):
    calls: dict = {}
    _stub_chat_internals(monkeypatch, calls)
    monkeypatch.setattr(picoclaw, "classify_route", lambda message, llm_fallback=True: {"route": "developer", "reason": "keyword match: developer"})

    result = picoclaw.chat("me ajuda a corrigir esse bug no codigo", "matue", stream=False, persist=False)

    assert result is not None
    assert calls["build_messages_role"] == "developer"  # the delegated role, not "matue"

    out = capsys.readouterr().out
    routed_lines = [line for line in out.splitlines() if '"type": "routed"' in line or '"type":"routed"' in line]
    assert routed_lines, f"expected a routed event in stdout, got: {out!r}"
    assert '"route": "developer"' in routed_lines[0] or '"route":"developer"' in routed_lines[0]


def test_chat_stays_with_matue_and_emits_no_routed_event(monkeypatch, capsys):
    calls: dict = {}
    _stub_chat_internals(monkeypatch, calls)
    monkeypatch.setattr(picoclaw, "classify_route", lambda message, llm_fallback=True: {"route": "matue", "reason": "no signal"})

    result = picoclaw.chat("oi, tudo bem?", "matue", stream=False, persist=False)

    assert result is not None
    assert calls["build_messages_role"] == "matue"
    out = capsys.readouterr().out
    assert '"type": "routed"' not in out and '"type":"routed"' not in out


def test_chat_with_non_matue_role_never_calls_classify_route(monkeypatch):
    calls: dict = {}
    _stub_chat_internals(monkeypatch, calls)

    def boom(*_a, **_k):
        raise AssertionError("classify_route should not run for an explicitly chosen role")

    monkeypatch.setattr(picoclaw, "classify_route", boom)

    result = picoclaw.chat("qualquer mensagem", "developer", stream=False, persist=False)
    assert result is not None
    assert calls["build_messages_role"] == "developer"


def test_chat_delegation_does_not_change_permission_profile(monkeypatch):
    """Delegation must never elevate permission: the specialist's tool calls still go through
    execute_tool_call with the exact permission_profile passed to the original chat() call.
    """
    calls: dict = {}
    _stub_chat_internals(monkeypatch, calls)
    monkeypatch.setattr(picoclaw, "classify_route", lambda message, llm_fallback=True: {"route": "developer", "reason": "x"})

    seen_profiles = []
    monkeypatch.setattr(
        picoclaw, "execute_tool_call",
        lambda name, args, role, iteration=1, permission_profile=None: seen_profiles.append(permission_profile) or {
            "output": {"content": "ok"}, "success": True, "blocked": False, "denied": False,
        },
    )

    responses = [
        {"content": "vou ler o arquivo", "tool_calls": [{"name": "file_read", "args": {"path": "a.txt"}}]},
        {"content": "resolvido", "tool_calls": []},
    ]
    call_count = {"n": 0}

    def fake_chat_once(messages, model, tool_schemas, timeout_seconds, options=None):
        response = responses[call_count["n"]]
        call_count["n"] += 1
        return response

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", fake_chat_once)

    picoclaw.chat(
        "corrija esse bug", "matue", stream=False, persist=False, permission_profile="read_only",
    )

    assert seen_profiles == ["read_only"]
