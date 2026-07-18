"""Tests for WP-13 (secure email): draft -> approval -> send, himalaya mocked."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


@pytest.fixture
def drafts_dir(tmp_path, monkeypatch):
    directory = tmp_path / "drafts"
    monkeypatch.setattr(picoclaw, "DRAFTS_DIR", str(directory))
    return directory


def test_email_draft_requires_to():
    result = picoclaw.cmd_email_draft(to="", subject="Hi", body="body text")
    assert "error" in result


def test_email_draft_creates_json_file(drafts_dir):
    result = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body="body text", thread_ref="thread-1")
    assert result["status"] == "draft"
    assert result["to"] == "a@example.com"

    draft_path = drafts_dir / f"{result['draft_id']}.json"
    assert draft_path.exists()
    on_disk = json.loads(draft_path.read_text(encoding="utf-8"))
    assert on_disk["subject"] == "Hi"
    assert on_disk["thread_ref"] == "thread-1"
    assert on_disk["sent_at"] is None


def test_email_drafts_list_filters_by_status_and_sorts_desc(drafts_dir, monkeypatch):
    times = iter([100.0, 200.0, 300.0])
    monkeypatch.setattr(picoclaw.time, "time", lambda: next(times))

    d1 = picoclaw.cmd_email_draft(to="a@example.com", subject="A", body="1")
    d2 = picoclaw.cmd_email_draft(to="b@example.com", subject="B", body="2")

    monkeypatch.setattr(
        picoclaw, "_send_email_via_himalaya", lambda to, subject, body: {"sent": True}
    )
    picoclaw.cmd_email_send(d2["draft_id"])

    all_drafts = picoclaw.cmd_email_drafts_list()
    assert [d["id"] for d in all_drafts] == [d2["draft_id"], d1["draft_id"]]

    only_sent = picoclaw.cmd_email_drafts_list(status="sent")
    assert [d["id"] for d in only_sent] == [d2["draft_id"]]

    only_draft = picoclaw.cmd_email_drafts_list(status="draft")
    assert [d["id"] for d in only_draft] == [d1["draft_id"]]


def test_email_send_missing_draft_errors(drafts_dir):
    result = picoclaw.cmd_email_send("does-not-exist")
    assert "error" in result


def test_email_send_success_marks_draft_sent(drafts_dir, monkeypatch):
    captured = {}

    def fake_send(to, subject, body):
        captured["args"] = (to, subject, body)
        return {"sent": True}

    monkeypatch.setattr(picoclaw, "_send_email_via_himalaya", fake_send)

    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body="body text")
    result = picoclaw.cmd_email_send(draft["draft_id"])

    assert result["sent"] is True
    assert captured["args"] == ("a@example.com", "Hi", "body text")

    on_disk = json.loads((drafts_dir / f"{draft['draft_id']}.json").read_text(encoding="utf-8"))
    assert on_disk["status"] == "sent"
    assert on_disk["sent_at"] is not None


def test_email_send_twice_is_refused(drafts_dir, monkeypatch):
    monkeypatch.setattr(picoclaw, "_send_email_via_himalaya", lambda to, subject, body: {"sent": True})

    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body="body text")
    first = picoclaw.cmd_email_send(draft["draft_id"])
    assert first["sent"] is True

    second = picoclaw.cmd_email_send(draft["draft_id"])
    assert "error" in second
    assert "already sent" in second["error"]


def test_email_send_failure_keeps_draft_unsent(drafts_dir, monkeypatch):
    monkeypatch.setattr(
        picoclaw, "_send_email_via_himalaya", lambda to, subject, body: {"error": "himalaya offline"}
    )

    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body="body text")
    result = picoclaw.cmd_email_send(draft["draft_id"])

    assert "error" in result
    on_disk = json.loads((drafts_dir / f"{draft['draft_id']}.json").read_text(encoding="utf-8"))
    assert on_disk["status"] == "draft"


def test_approval_preview_includes_full_body(drafts_dir):
    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body="short body")
    preview = picoclaw._email_send_approval_preview({"draft_id": draft["draft_id"]})

    assert preview["to"] == "a@example.com"
    assert preview["subject"] == "Hi"
    assert preview["body"] == "short body"
    assert "body_truncated" not in preview


def test_approval_preview_truncates_oversized_body(drafts_dir):
    long_body = "x" * (picoclaw.EMAIL_BODY_PREVIEW_MAX_CHARS + 500)
    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi", body=long_body)
    preview = picoclaw._email_send_approval_preview({"draft_id": draft["draft_id"]})

    assert len(preview["body"]) < len(long_body)
    assert preview["body_truncated"] is True
    assert preview["draft_path"].endswith(f"{draft['draft_id']}.json")


def test_email_draft_is_safe_and_email_send_needs_approval():
    policy = picoclaw._load_policy()
    assert picoclaw.classify_tool_call("email_draft", {"to": "a@example.com", "body": "x"}, policy) == "safe"
    assert picoclaw.classify_tool_call("email_send", {"draft_id": "abc"}, policy) == "needs_approval"


def test_execute_tool_call_email_send_emits_enriched_preview_and_requires_approval(drafts_dir, monkeypatch):
    events = []
    monkeypatch.setattr(picoclaw, "emit_event", lambda event, **kwargs: events.append((event, kwargs)))
    monkeypatch.setattr(picoclaw, "HOOK_MANAGER", type("H", (), {"run": staticmethod(lambda *a, **k: None)})())

    sent_calls = []
    monkeypatch.setattr(
        picoclaw, "_send_email_via_himalaya",
        lambda to, subject, body: sent_calls.append((to, subject, body)) or {"sent": True},
    )

    draft = picoclaw.cmd_email_draft(to="a@example.com", subject="Hi there", body="Full body text")

    # Denied: himalaya must never be called.
    monkeypatch.setattr(picoclaw, "_read_approval_response", lambda _approval_id: {"approved": False})
    denied = picoclaw.execute_tool_call("email_send", {"draft_id": draft["draft_id"]}, "developer")
    assert denied["denied"] is True
    assert sent_calls == []

    approval_events = [kwargs for name, kwargs in events if name == "approval_required"]
    assert approval_events, "expected an approval_required event"
    preview_args = approval_events[-1]["args"]
    assert preview_args["to"] == "a@example.com"
    assert preview_args["subject"] == "Hi there"
    assert preview_args["body"] == "Full body text"

    # Approved: himalaya is called exactly once and the draft is marked sent.
    monkeypatch.setattr(picoclaw, "_read_approval_response", lambda _approval_id: {"approved": True})
    approved = picoclaw.execute_tool_call("email_send", {"draft_id": draft["draft_id"]}, "developer")
    assert approved["success"] is True
    assert sent_calls == [("a@example.com", "Hi there", "Full body text")]


def test_cli_email_draft_send_and_list_roundtrip(drafts_dir, monkeypatch, capsys):
    monkeypatch.setattr(picoclaw, "_send_email_via_himalaya", lambda to, subject, body: {"sent": True})

    monkeypatch.setattr(
        sys, "argv",
        ["picoclaw", "email-draft", "--to", "a@example.com", "--subject", "Hi", "--body", "hello"],
    )
    with pytest.raises(SystemExit):
        picoclaw.main()
    draft_out = json.loads(capsys.readouterr().out)
    assert draft_out["status"] == "draft"
    draft_id = draft_out["draft_id"]

    monkeypatch.setattr(sys, "argv", ["picoclaw", "email-drafts-list"])
    with pytest.raises(SystemExit):
        picoclaw.main()
    listed = json.loads(capsys.readouterr().out)
    assert any(d["id"] == draft_id for d in listed)

    monkeypatch.setattr(sys, "argv", ["picoclaw", "email-send", "--draft-id", draft_id])
    with pytest.raises(SystemExit):
        picoclaw.main()
    send_out = json.loads(capsys.readouterr().out)
    assert send_out["sent"] is True
