"""Tests for WP-08: picoclaw.py's fs_scan/fs_plan/fs_apply/fs_undo tools -- the 4-layer policy
wiring, `_dispatch_tool` mapping to `cmd_fs_*`, and the `fs-scan`/`fs-plan`/`fs-apply`/`fs-undo`
CLI subcommands. Manifests are redirected to a tmp_path via monkeypatching picoclaw.FS_TASKS_DIR/
FS_TRASH_DIR so tests never touch the real agent/tasks or agent/trash directories.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.safety.policy import classify_tool_call  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_fs_dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(picoclaw, "FS_TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(picoclaw, "FS_TRASH_DIR", str(tmp_path / "trash"))


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


POLICY = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))["policy"]


# ── policy classification (4-layer wiring) ──────────────────────────────────

def test_fs_scan_and_fs_plan_are_safe():
    assert classify_tool_call("fs_scan", {"root": "C:/toneclaw/dl"}, POLICY) == "safe"
    assert classify_tool_call("fs_plan", {"root": "C:/toneclaw/dl", "action": "organize_by_extension"}, POLICY) == "safe"


def test_fs_scan_blocks_sensitive_root():
    assert classify_tool_call("fs_scan", {"root": "C:/Windows/System32"}, POLICY) == "blocked"


def test_fs_apply_and_fs_undo_need_approval():
    assert classify_tool_call("fs_apply", {"manifest_id": "fsplan_x"}, POLICY) == "needs_approval"
    assert classify_tool_call("fs_undo", {"manifest_id": "fsplan_x"}, POLICY) == "needs_approval"


# ── _dispatch_tool mapping ───────────────────────────────────────────────────

def test_dispatch_tool_maps_fs_scan(tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    result = picoclaw._dispatch_tool("fs_scan", {"root": str(tmp_path)}, role="developer")
    assert result["file_count"] == 1


def test_dispatch_tool_maps_fs_plan_and_fs_apply_and_fs_undo(tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    (tmp_path / "b.jpg").write_text("2", encoding="utf-8")

    plan_result = picoclaw._dispatch_tool(
        "fs_plan", {"root": str(tmp_path), "action": "organize_by_extension"}, role="developer",
    )
    manifest_id = plan_result["id"]
    assert plan_result["status"] == "planned"

    apply_result = picoclaw._dispatch_tool("fs_apply", {"manifest_id": manifest_id}, role="developer")
    assert apply_result["status"] == "applied"
    assert (tmp_path / "txt" / "a.txt").is_file()

    undo_result = picoclaw._dispatch_tool("fs_undo", {"manifest_id": manifest_id}, role="developer")
    assert undo_result["status"] == "undone"
    assert (tmp_path / "a.txt").is_file()
    assert not (tmp_path / "txt").exists()


def test_dispatch_tool_fs_apply_unknown_manifest_errors_cleanly():
    result = picoclaw._dispatch_tool("fs_apply", {"manifest_id": "fsplan_nope"}, role="developer")
    assert "error" in result


# ── fs_apply approval preview ────────────────────────────────────────────────

def test_fs_apply_approval_preview_includes_full_manifest(tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    plan_result = picoclaw.cmd_fs_plan(str(tmp_path), "organize_by_extension")
    preview = picoclaw._fs_apply_approval_preview({"manifest_id": plan_result["id"]})
    assert preview["manifest"]["id"] == plan_result["id"]
    assert preview["op_count"] == 1


def test_fs_apply_approval_preview_unknown_manifest_falls_back_to_raw_args():
    preview = picoclaw._fs_apply_approval_preview({"manifest_id": "fsplan_nope"})
    assert preview == {"manifest_id": "fsplan_nope"}


# ── CLI subcommands ──────────────────────────────────────────────────────────

def test_cli_fs_scan(monkeypatch, capsys, tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    (tmp_path / "b.jpg").write_text("2", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["fs-scan", "--root", str(tmp_path)])
    assert code == 0
    assert payload["file_count"] == 2


def test_cli_fs_scan_with_extension_filter(monkeypatch, capsys, tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    (tmp_path / "b.jpg").write_text("2", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["fs-scan", "--root", str(tmp_path), "--extension", "txt"])
    assert code == 0
    assert payload["file_count"] == 1


def test_cli_fs_plan_then_apply_then_undo_lifecycle(monkeypatch, capsys, tmp_path):
    (tmp_path / "report.txt").write_text("1", encoding="utf-8")
    (tmp_path / "photo.jpg").write_text("2", encoding="utf-8")

    code, payload = _run(
        monkeypatch, capsys,
        ["fs-plan", "--root", str(tmp_path), "--action", "organize_by_extension"],
    )
    assert code == 0
    manifest_id = payload["id"]
    assert len(payload["ops"]) == 2

    code, payload = _run(monkeypatch, capsys, ["fs-apply", "--manifest-id", manifest_id])
    assert code == 0
    assert payload["applied_count"] == 2
    assert (tmp_path / "txt" / "report.txt").is_file()
    assert (tmp_path / "jpg" / "photo.jpg").is_file()

    code, payload = _run(monkeypatch, capsys, ["fs-undo", "--manifest-id", manifest_id])
    assert code == 0
    assert payload["undone_count"] == 2
    assert (tmp_path / "report.txt").is_file()
    assert (tmp_path / "photo.jpg").is_file()


def test_cli_fs_apply_unknown_manifest_errors_cleanly(monkeypatch, capsys):
    code, payload = _run(monkeypatch, capsys, ["fs-apply", "--manifest-id", "fsplan_nope"])
    assert code == 0  # CLI always exits 0; the error lives inside the JSON payload
    assert "error" in payload


def test_cli_fs_plan_invalid_action_errors_cleanly(monkeypatch, capsys, tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    code, payload = _run(
        monkeypatch, capsys,
        ["fs-plan", "--root", str(tmp_path), "--action", "not_a_real_action"],
    )
    assert code == 0
    assert "error" in payload


def test_cli_fs_apply_confirm_large_batch_flag(monkeypatch, capsys, tmp_path):
    for i in range(5):
        (tmp_path / f"f{i}.txt").write_text(str(i), encoding="utf-8")

    _, payload = _run(monkeypatch, capsys, ["fs-plan", "--root", str(tmp_path), "--action", "organize_by_extension"])
    manifest_id = payload["id"]

    # Not exercising the real threshold (200) here -- just confirming the CLI plumbs the flag
    # through to fsops_apply without erroring.
    code, payload = _run(
        monkeypatch, capsys,
        ["fs-apply", "--manifest-id", manifest_id, "--confirm-large-batch"],
    )
    assert code == 0
    assert payload["applied_count"] == 5
