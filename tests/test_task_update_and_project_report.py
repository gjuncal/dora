"""Tests for WP-14 (project management): batch task_update with full-preview approval, and
project_report aggregating real Vikunja + session data.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


def _fake_task(task_id, title="T", priority=1, done=False, due_date=""):
    return {"task": {"id": task_id, "title": title, "priority": priority, "done": done, "due_date": due_date}}


# ── _shift_due_date ──────────────────────────────────────────────────────────

def test_shift_due_date_moves_forward_from_existing_date():
    shifted = picoclaw._shift_due_date("2026-01-01T00:00:00Z", 7)
    assert shifted.startswith("2026-01-08T00:00:00")


def test_shift_due_date_falls_back_to_now_when_no_existing_date(monkeypatch):
    import datetime

    fixed_now = datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc)

    class _FixedDatetime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now

    monkeypatch.setattr(picoclaw.datetime, "datetime", _FixedDatetime)
    shifted = picoclaw._shift_due_date("", 7)
    assert shifted.startswith("2026-06-08T00:00:00")


# ── _compute_task_update_changes ─────────────────────────────────────────────

def test_compute_changes_for_title_and_priority(monkeypatch):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old", priority=1))
    changes = picoclaw._compute_task_update_changes([1], {"title": "New", "priority": 5})
    assert changes == [
        {
            "id": 1,
            "title": "Old",
            "fields": {
                "title": {"old": "Old", "new": "New"},
                "priority": {"old": 1, "new": 5},
            },
            "_new_fields": {"title": "New", "priority": 5},
        }
    ]


def test_compute_changes_with_due_date_shift(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_dispatch_sidecar_vja_get",
        lambda tid: _fake_task(tid, due_date="2026-01-01T00:00:00Z"),
    )
    changes = picoclaw._compute_task_update_changes([9], {"due_date_shift_days": 7})
    assert changes[0]["fields"]["due_date"]["old"] == "2026-01-01T00:00:00Z"
    assert changes[0]["fields"]["due_date"]["new"].startswith("2026-01-08T00:00:00")
    assert changes[0]["_new_fields"]["due_date"].startswith("2026-01-08T00:00:00")


def test_compute_changes_absolute_due_date_takes_priority_over_shift(monkeypatch):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, due_date="2026-01-01T00:00:00Z"))
    changes = picoclaw._compute_task_update_changes([1], {"due_date": "2027-01-01", "due_date_shift_days": 7})
    assert changes[0]["fields"]["due_date"]["new"] == "2027-01-01"


def test_compute_changes_records_error_for_task_that_cannot_be_fetched(monkeypatch):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: {"error": "not found"})
    changes = picoclaw._compute_task_update_changes([404], {"title": "New"})
    assert changes == [{"id": 404, "error": "not found"}]


def test_compute_changes_handles_multiple_tasks_independently(monkeypatch):
    def fake_get(tid):
        return _fake_task(tid, title=f"Task {tid}")

    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", fake_get)
    changes = picoclaw._compute_task_update_changes([1, 2, 3], {"done": True})
    assert [c["id"] for c in changes] == [1, 2, 3]
    assert all(c["fields"]["done"] == {"old": False, "new": True} for c in changes)


# ── _task_update_approval_preview ────────────────────────────────────────────

def test_approval_preview_includes_changes_and_never_writes(monkeypatch):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old"))

    def boom(*_a, **_k):
        raise AssertionError("preview must never write")

    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_update_one", boom)

    preview = picoclaw._task_update_approval_preview({"task_ids": [1, 2], "title": "New"})
    assert preview["task_ids"] == [1, 2]
    assert preview["title"] == "New"
    assert len(preview["changes"]) == 2
    assert "_new_fields" not in preview["changes"][0]  # internal field stripped from the preview


def test_approval_preview_passthrough_when_task_ids_missing():
    preview = picoclaw._task_update_approval_preview({"title": "New"})
    assert preview == {"title": "New"}


# ── _dispatch_task_update_batch ──────────────────────────────────────────────

def test_dispatch_batch_applies_computed_changes(monkeypatch):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old"))
    applied = []
    monkeypatch.setattr(
        picoclaw, "_dispatch_sidecar_vja_update_one",
        lambda tid, fields: applied.append((tid, fields)) or {"updated": True, "task": {"id": tid, **fields}},
    )

    result = picoclaw._dispatch_task_update_batch({"task_ids": [1, 2], "priority": 9})
    assert result["updated_count"] == 2
    assert result["failed_count"] == 0
    assert applied == [(1, {"priority": 9}), (2, {"priority": 9})]


def test_dispatch_batch_reports_partial_failure(monkeypatch):
    def fake_get(tid):
        if tid == 2:
            return {"error": "not found"}
        return _fake_task(tid)

    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", fake_get)
    monkeypatch.setattr(
        picoclaw, "_dispatch_sidecar_vja_update_one",
        lambda tid, fields: {"updated": True, "task": {"id": tid}},
    )

    result = picoclaw._dispatch_task_update_batch({"task_ids": [1, 2], "done": True})
    assert result["updated_count"] == 1
    assert result["failed_count"] == 1
    assert result["results"][1]["error"] == "not found"


def test_dispatch_batch_requires_non_empty_task_ids():
    result = picoclaw._dispatch_task_update_batch({"task_ids": []})
    assert "error" in result


# ── classification ───────────────────────────────────────────────────────────

def test_task_update_needs_approval_and_project_report_is_safe():
    policy = picoclaw._load_policy()
    assert picoclaw.classify_tool_call("task_update", {"task_ids": [1]}, policy) == "needs_approval"
    assert picoclaw.classify_tool_call("project_report", {}, policy) == "safe"


# ── execute_tool_call end-to-end (enriched preview, deny/approve) ───────────

def test_execute_tool_call_task_update_denied_never_writes(monkeypatch):
    events = []
    monkeypatch.setattr(picoclaw, "emit_event", lambda event, **kwargs: events.append((event, kwargs)))
    monkeypatch.setattr(picoclaw, "HOOK_MANAGER", type("H", (), {"run": staticmethod(lambda *a, **k: None)})())
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old"))

    def boom(*_a, **_k):
        raise AssertionError("denied task_update must never write")

    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_update_one", boom)
    monkeypatch.setattr(picoclaw, "_read_approval_response", lambda _id: {"approved": False})

    result = picoclaw.execute_tool_call("task_update", {"task_ids": [1], "title": "New"}, "developer")
    assert result["denied"] is True

    approval_events = [kwargs for name, kwargs in events if name == "approval_required"]
    assert approval_events
    assert approval_events[-1]["args"]["changes"][0]["fields"]["title"] == {"old": "Old", "new": "New"}


def test_execute_tool_call_task_update_approved_writes_and_succeeds(monkeypatch):
    monkeypatch.setattr(picoclaw, "emit_event", lambda *a, **k: None)
    monkeypatch.setattr(picoclaw, "HOOK_MANAGER", type("H", (), {"run": staticmethod(lambda *a, **k: None)})())
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old"))
    applied = []
    monkeypatch.setattr(
        picoclaw, "_dispatch_sidecar_vja_update_one",
        lambda tid, fields: applied.append((tid, fields)) or {"updated": True, "task": {"id": tid}},
    )
    monkeypatch.setattr(picoclaw, "_read_approval_response", lambda _id: {"approved": True})

    result = picoclaw.execute_tool_call("task_update", {"task_ids": [1], "title": "New"}, "developer")
    assert result["success"] is True
    assert applied == [(1, {"title": "New"})]


# ── project_report ───────────────────────────────────────────────────────────

def test_project_report_cites_real_task_and_session_ids(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_run_sidecar_json",
        lambda bin_name, cmd, timeout=15: (
            {"ok": True, "configured": True, "data": [{"id": 1, "title": "Proj A"}]}
            if cmd[0] == "projects"
            else {
                "ok": True, "configured": True,
                "data": [
                    {"id": 101, "title": "Write intro", "done": False, "priority": 3, "due_date": "2026-08-01"},
                    {"id": 102, "title": "Submit draft", "done": True, "priority": 1, "due_date": ""},
                ],
            }
        ),
    )
    monkeypatch.setattr(picoclaw, "sessions_list", lambda limit=10: [{"id": "sess_1", "title": "Chat", "role": "developer"}])
    monkeypatch.setattr(picoclaw, "sessions_stats", lambda: {"total_sessions": 5, "by_role": {"developer": 5}})

    report = picoclaw.cmd_project_report()
    assert report["open_task_count"] == 1
    assert report["done_task_count"] == 1
    assert report["vikunja_configured"] is True
    assert "#101" in report["report_markdown"]
    assert "Write intro" in report["report_markdown"]
    assert "sess_1" in report["report_markdown"]
    assert "Total sessions: 5" in report["report_markdown"]


def test_project_report_handles_vikunja_not_configured(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_run_sidecar_json",
        lambda bin_name, cmd, timeout=15: {"ok": False, "configured": False, "error": "not configured"},
    )
    monkeypatch.setattr(picoclaw, "sessions_list", lambda limit=10: [])
    monkeypatch.setattr(picoclaw, "sessions_stats", lambda: {})

    report = picoclaw.cmd_project_report()
    assert report["vikunja_configured"] is False
    assert "Vikunja is not configured" in report["report_markdown"]
    assert "No recent sessions" in report["report_markdown"]


def test_cli_task_update_batch_subcommand(monkeypatch, capsys):
    monkeypatch.setattr(picoclaw, "_dispatch_sidecar_vja_get", lambda tid: _fake_task(tid, title="Old"))
    applied = []
    monkeypatch.setattr(
        picoclaw, "_dispatch_sidecar_vja_update_one",
        lambda tid, fields: applied.append((tid, fields)) or {"updated": True, "task": {"id": tid}},
    )
    monkeypatch.setattr(
        sys, "argv",
        ["picoclaw", "task-update-batch", "--task-ids-json", "[1, 2]", "--priority", "5"],
    )

    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    assert exc_info.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["updated_count"] == 2
    assert applied == [(1, {"priority": 5}), (2, {"priority": 5})]


def test_cli_task_update_batch_rejects_invalid_task_ids_json(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["picoclaw", "task-update-batch", "--task-ids-json", "{bad"])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    assert exc_info.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert "error" in out


def test_cli_project_report_subcommand(monkeypatch, capsys):
    monkeypatch.setattr(
        picoclaw, "_run_sidecar_json",
        lambda bin_name, cmd, timeout=15: {"ok": False, "configured": False, "error": "not configured"},
    )
    monkeypatch.setattr(picoclaw, "sessions_list", lambda limit=10: [])
    monkeypatch.setattr(picoclaw, "sessions_stats", lambda: {})
    monkeypatch.setattr(sys, "argv", ["picoclaw", "project-report"])

    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    assert exc_info.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["vikunja_configured"] is False
