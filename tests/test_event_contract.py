import json
import pathlib
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.runtime.events import emit_event  # type: ignore  # noqa: E402


def _contract() -> dict:
    return json.loads((ROOT / "agent" / "event-contract.json").read_text(encoding="utf-8"))


def _assert_valid(event: dict, spec: dict) -> None:
    for field in spec["required"]:
        assert field in event
    for field, field_spec in spec["fields"].items():
        if "const" in field_spec and field in event:
            assert event[field] == field_spec["const"]


def test_event_contract_has_required_runtime_events():
    events = _contract()["events"]

    for event_type in [
        "routed",
        "thinking",
        "tool_start",
        "tool_result",
        "approval_required",
        "tool_blocked",
        "escalating",
        "loop_limit_reached",
        "final",
        "steering",
    ]:
        assert event_type in events


def test_golden_ndjson_events_match_contract(capsys):
    events = _contract()["events"]
    golden = [
        {"type": "routed", "route": "developer", "reason": "keyword match: developer"},
        {"type": "thinking", "response": "partial", "tier": 3, "model": "local"},
        {"type": "tool_start", "tool": "file_read", "args": {"path": "README.md"}, "iteration": 1},
        {
            "type": "tool_result",
            "tool": "file_read",
            "output_preview": "ok",
            "result": {"path": "README.md", "size": 2},
            "success": True,
            "iteration": 1,
        },
        {
            "type": "approval_required",
            "tool": "shell",
            "args": {"command": "echo ok"},
            "approval_id": "approval-1",
            "iteration": 1,
        },
        {"type": "tool_blocked", "tool": "shell", "reason": "blocked", "iteration": 1},
        {"type": "escalating", "from_tier": 3, "to_tier": 4, "reason": "complex_query"},
        {"type": "loop_limit_reached", "max": 5},
        {"type": "final", "response": "done", "tier": 3, "model": "local", "iterations": 1},
    ]

    for payload in golden:
        _assert_valid(payload, events[payload["type"]])
        emitted = emit_event(payload["type"], **{k: v for k, v in payload.items() if k != "type"})
        assert emitted == payload

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines == golden


def test_stdin_control_events_match_contract():
    events = _contract()["events"]
    approval = {"approved": True, "approval_id": "approval-1"}
    steering = {"type": "steering", "action": "read_only"}

    _assert_valid(approval, events["approval_response"])
    _assert_valid(steering, events["steering"])
