"""CLI-level tests for `picoclaw.py task-* ...` (WP-07): the desktop-app-facing surface for
DoraTask operations, exposed through the already-packaged picoclaw sidecar rather than a second
sidecar for dora_gateway.py.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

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


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


def test_task_create_plan_run_status_list_approve_roundtrip(tmp_path, monkeypatch, capsys, stub_dispatch):
    db = str(tmp_path / "dora.db")

    code, out = _run(monkeypatch, capsys, ["task-create", "--goal", "read then write", "--profile", "dev", "--db", db])
    assert code == 0
    assert out["task"]["status"] == "draft"
    task_id = out["task"]["id"]

    steps_json = json.dumps([
        {"description": "read", "tool": "file_read", "tool_args": {"path": "a.txt"}},
        {"description": "write", "tool": "file_write", "tool_args": {"path": "b.txt"}},
    ])
    code, out = _run(monkeypatch, capsys, ["task-plan", task_id, "--steps-json", steps_json, "--db", db])
    assert code == 0
    assert out["task"]["status"] == "planned"

    code, out = _run(monkeypatch, capsys, ["task-run", task_id, "--db", db])
    assert code == 0
    assert out["task"]["status"] == "blocked"
    approval_id = out["task"]["steps"][1]["approval_id"]
    assert approval_id

    code, out = _run(monkeypatch, capsys, ["task-status", task_id, "--db", db])
    assert code == 0
    assert out["task"]["id"] == task_id
    assert len(out["events"]) > 0

    code, out = _run(monkeypatch, capsys, ["task-list", "--db", db])
    assert code == 0
    assert any(t["id"] == task_id for t in out["tasks"])

    code, out = _run(monkeypatch, capsys, ["task-approve", task_id, approval_id, "--db", db])
    assert code == 0
    assert out["task"]["status"] == "completed"
    assert stub_dispatch[-1][0] == "file_write"


def test_task_deny_via_cli(tmp_path, monkeypatch, capsys, stub_dispatch):
    db = str(tmp_path / "dora.db")
    _, out = _run(monkeypatch, capsys, ["task-create", "--goal", "g", "--db", db])
    task_id = out["task"]["id"]

    steps_json = json.dumps([{"description": "write", "tool": "file_write", "tool_args": {"path": "b.txt"}}])
    _run(monkeypatch, capsys, ["task-plan", task_id, "--steps-json", steps_json, "--db", db])
    _, out = _run(monkeypatch, capsys, ["task-run", task_id, "--db", db])
    approval_id = out["task"]["steps"][0]["approval_id"]

    code, out = _run(monkeypatch, capsys, ["task-deny", task_id, approval_id, "--reason", "no", "--db", db])
    assert code == 0
    assert out["task"]["status"] == "failed"
    assert out["task"]["steps"][0]["error"] == "no"


def test_task_plan_tolerates_utf8_bom_in_steps_file(tmp_path, monkeypatch, capsys, stub_dispatch):
    """Regression test: Windows tools (PowerShell Out-File, Notepad "UTF-8") commonly write a
    BOM-prefixed UTF-8 file. json.loads chokes on the raw BOM byte; utf-8-sig strips it.
    """
    db = str(tmp_path / "dora.db")
    steps_file = tmp_path / "steps.json"
    payload = json.dumps([{"description": "read", "tool": "file_read", "tool_args": {"path": "a.txt"}}])
    steps_file.write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))

    _, out = _run(monkeypatch, capsys, ["task-create", "--goal", "g", "--db", db])
    task_id = out["task"]["id"]

    code, out = _run(monkeypatch, capsys, ["task-plan", task_id, "--steps-file", str(steps_file), "--db", db])
    assert code == 0
    assert out["task"]["status"] == "planned"


def test_task_plan_with_invalid_steps_json_errors_cleanly(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "dora.db")
    _, out = _run(monkeypatch, capsys, ["task-create", "--goal", "g", "--db", db])
    task_id = out["task"]["id"]

    code, out = _run(monkeypatch, capsys, ["task-plan", task_id, "--steps-json", "{not valid", "--db", db])
    assert code == 1
    assert out["ok"] is False


def test_task_create_requires_goal(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "dora.db")
    code, out = _run(monkeypatch, capsys, ["task-create", "--db", db])
    assert code == 1
    assert out["ok"] is False


def test_task_status_for_unknown_task_errors(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "dora.db")
    code, out = _run(monkeypatch, capsys, ["task-status", "no-such-task", "--db", db])
    assert code == 1
    assert out["ok"] is False


def test_task_cancel_via_cli(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "dora.db")
    _, out = _run(monkeypatch, capsys, ["task-create", "--goal", "g", "--db", db])
    task_id = out["task"]["id"]

    code, out = _run(monkeypatch, capsys, ["task-cancel", task_id, "--reason", "changed my mind", "--db", db])
    assert code == 0
    assert out["task"]["status"] == "canceled"


def test_dora_gateway_and_picoclaw_task_cli_share_the_same_db(tmp_path, monkeypatch, capsys, stub_dispatch):
    """A task created via dora_gateway.py (the future home-server entry point) must be visible
    and operable via picoclaw's task-* subcommands (the desktop sidecar entry point), and vice
    versa -- they are two CLI faces over the same SQLite file.
    """
    import dora_gateway  # type: ignore

    db = str(tmp_path / "dora.db")
    code = dora_gateway.main(["task", "create", "--goal", "shared goal", "--db", db])
    assert code == 0
    gw_out = json.loads(capsys.readouterr().out)
    task_id = gw_out["task"]["id"]

    code, out = _run(monkeypatch, capsys, ["task-status", task_id, "--db", db])
    assert code == 0
    assert out["task"]["goal"] == "shared goal"
