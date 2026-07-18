from __future__ import annotations

import builtins
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.runtime.events import emit_event, emit_json_line  # type: ignore  # noqa: E402


def test_emit_event_emits_single_json_line(monkeypatch):
    lines: list[str] = []

    def fake_print(*args, **kwargs):  # noqa: ANN001, D401
        lines.append(args[0])

    monkeypatch.setattr(builtins, "print", fake_print)

    payload = emit_event("thinking", response="hello", tier=3, provider="ollama")

    assert payload == {"type": "thinking", "response": "hello", "tier": 3, "provider": "ollama"}
    assert len(lines) == 1
    assert json.loads(lines[0]) == payload


def test_emit_json_line_keeps_raw_payload(monkeypatch):
    lines: list[str] = []

    def fake_print(*args, **kwargs):  # noqa: ANN001, D401
        lines.append(args[0])

    monkeypatch.setattr(builtins, "print", fake_print)

    emit_json_line({"keepalive": True})

    assert len(lines) == 1
    assert json.loads(lines[0]) == {"keepalive": True}
