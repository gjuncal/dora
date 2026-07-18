"""CLI-level tests for `dora_gateway.py task ...` (WP-05): argument wiring, not just the
underlying orchestrator functions already covered by tests/test_dora_tasks.py.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dora_gateway  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402


@pytest.fixture
def stub_dispatch(monkeypatch):
    calls: list[tuple[str, dict]] = []

    def fake_dispatch(name, args, role):
        calls.append((name, dict(args)))
        if name == "file_read":
            return {"content": "hello"}
        if name == "file_write":
            return {"written": True}
        return {"error": f"unhandled: {name}"}

    monkeypatch.setattr(picoclaw, "_dispatch_tool", fake_dispatch)
    return calls


def _run(argv, capsys):
    code = dora_gateway.main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_task_create_plan_run_status_list_roundtrip(tmp_path, capsys, stub_dispatch):
    db = str(tmp_path / "dora.db")

    code, out = _run(["task", "create", "--goal", "read then write", "--profile", "dev", "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "draft"
    task_id = out["task"]["id"]

    steps_json = json.dumps([
        {"description": "read", "tool": "file_read", "tool_args": {"path": "a.txt"}},
        {"description": "write", "tool": "file_write", "tool_args": {"path": "b.txt"}},
    ])
    code, out = _run(["task", "plan", task_id, "--steps-json", steps_json, "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "planned"

    code, out = _run(["task", "run", task_id, "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "blocked"
    approval_id = out["task"]["steps"][1]["approval_id"]
    assert approval_id

    code, out = _run(["task", "status", task_id, "--db", db], capsys)
    assert code == 0
    assert out["task"]["id"] == task_id
    assert isinstance(out["events"], list) and len(out["events"]) > 0

    code, out = _run(["task", "list", "--db", db], capsys)
    assert code == 0
    assert any(t["id"] == task_id for t in out["tasks"])

    code, out = _run(["task", "approve", task_id, approval_id, "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "completed"
    assert stub_dispatch[-1][0] == "file_write"


def test_task_deny_fails_task_via_cli(tmp_path, capsys, stub_dispatch):
    db = str(tmp_path / "dora.db")
    _, out = _run(["task", "create", "--goal", "g", "--profile", "dev", "--db", db], capsys)
    task_id = out["task"]["id"]

    steps_json = json.dumps([{"description": "write", "tool": "file_write", "tool_args": {"path": "b.txt"}}])
    _run(["task", "plan", task_id, "--steps-json", steps_json, "--db", db], capsys)
    _, out = _run(["task", "run", task_id, "--db", db], capsys)
    approval_id = out["task"]["steps"][0]["approval_id"]

    code, out = _run(["task", "deny", task_id, approval_id, "--reason", "no", "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "failed"
    assert out["task"]["steps"][0]["error"] == "no"


def test_task_plan_with_invalid_steps_json_errors_cleanly(tmp_path, capsys):
    db = str(tmp_path / "dora.db")
    _, out = _run(["task", "create", "--goal", "g", "--db", db], capsys)
    task_id = out["task"]["id"]

    code, out = _run(["task", "plan", task_id, "--steps-json", "{not valid json", "--db", db], capsys)
    assert code == 1
    assert out["ok"] is False
    assert "invalid" in out["error"].lower()


def test_task_plan_reads_steps_from_file(tmp_path, capsys, stub_dispatch):
    db = str(tmp_path / "dora.db")
    steps_file = tmp_path / "steps.json"
    steps_file.write_text(
        json.dumps([{"description": "read", "tool": "file_read", "tool_args": {"path": "a.txt"}}]),
        encoding="utf-8",
    )

    _, out = _run(["task", "create", "--goal", "g", "--db", db], capsys)
    task_id = out["task"]["id"]

    code, out = _run(["task", "plan", task_id, "--steps-file", str(steps_file), "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "planned"
    assert out["task"]["steps"][0]["tool"] == "file_read"


def test_task_plan_tolerates_utf8_bom_in_steps_file(tmp_path, capsys, stub_dispatch):
    """Regression: Windows tools (PowerShell Out-File, Notepad "UTF-8") commonly write a
    BOM-prefixed UTF-8 file; json.loads chokes on the raw BOM byte, utf-8-sig strips it.
    """
    db = str(tmp_path / "dora.db")
    steps_file = tmp_path / "steps.json"
    payload = json.dumps([{"description": "read", "tool": "file_read", "tool_args": {"path": "a.txt"}}])
    steps_file.write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))

    _, out = _run(["task", "create", "--goal", "g", "--db", db], capsys)
    task_id = out["task"]["id"]

    code, out = _run(["task", "plan", task_id, "--steps-file", str(steps_file), "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "planned"


def test_task_status_for_unknown_task_errors(tmp_path, capsys):
    db = str(tmp_path / "dora.db")
    code, out = _run(["task", "status", "no-such-task", "--db", db], capsys)
    assert code == 1
    assert out["ok"] is False


def test_task_cancel_via_cli(tmp_path, capsys):
    db = str(tmp_path / "dora.db")
    _, out = _run(["task", "create", "--goal", "g", "--db", db], capsys)
    task_id = out["task"]["id"]

    code, out = _run(["task", "cancel", task_id, "--reason", "changed my mind", "--db", db], capsys)
    assert code == 0
    assert out["task"]["status"] == "canceled"
