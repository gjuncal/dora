"""Tests for WP-10: picoclaw.py's git_status/repo_search/git_branch/git_commit tools.

Uses a real temporary git repository (git init -> commit -> branch -> commit) rather than
mocking subprocess, since the whole point of this WP is real git plumbing behavior including
graceful degradation when the cwd is not a git repo at all (true for this project itself).
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.safety.policy import classify_tool_call  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402

POLICY = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))["policy"]


def _git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=15)


@pytest.fixture
def git_repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@toneclaw.local")
    _git(repo, "config", "user.name", "ToneClaw Test")
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial commit")

    monkeypatch.setattr(picoclaw, "PROJECT_ROOT", str(repo))
    return repo


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


# ── git_status ────────────────────────────────────────────────────────────────

def test_git_status_clean_repo(git_repo):
    result = picoclaw.cmd_git_status()
    assert result["clean"] is True
    assert result["changes"] == []
    assert result["branch"] in ("main", "master")


def test_git_status_reports_untracked_and_modified_files(git_repo):
    (git_repo / "new_file.txt").write_text("new", encoding="utf-8")
    (git_repo / "README.md").write_text("changed\n", encoding="utf-8")
    result = picoclaw.cmd_git_status()
    assert result["clean"] is False
    paths = {c["path"] for c in result["changes"]}
    assert "new_file.txt" in paths
    assert "README.md" in paths


def test_git_status_degrades_cleanly_outside_git_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(picoclaw, "PROJECT_ROOT", str(tmp_path))
    result = picoclaw.cmd_git_status()
    assert "error" in result


# ── git_branch ────────────────────────────────────────────────────────────────

def test_git_branch_creates_and_checks_out_task_branch(git_repo):
    result = picoclaw.cmd_git_branch("fix-red-test")
    assert result["created"] is True
    assert result["branch"] == "task/fix-red-test"
    current = _git(git_repo, "branch", "--show-current").stdout.strip()
    assert current == "task/fix-red-test"


def test_git_branch_rejects_unsafe_task_id(git_repo):
    result = picoclaw.cmd_git_branch("../escape; rm -rf")
    assert "error" in result


def test_git_branch_rejects_empty_task_id(git_repo):
    result = picoclaw.cmd_git_branch("")
    assert "error" in result


def test_git_branch_duplicate_name_errors_cleanly(git_repo):
    picoclaw.cmd_git_branch("dup")
    _git(git_repo, "checkout", "-q", "main")
    result = picoclaw.cmd_git_branch("dup")
    assert "error" in result


def test_git_branch_degrades_cleanly_outside_git_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(picoclaw, "PROJECT_ROOT", str(tmp_path))
    result = picoclaw.cmd_git_branch("some-task")
    assert "error" in result


# ── git_commit ────────────────────────────────────────────────────────────────

def test_git_commit_stages_and_commits_with_task_reference(git_repo):
    picoclaw.cmd_git_branch("fix-red-test")
    (git_repo / "fix.py").write_text("print('fixed')\n", encoding="utf-8")

    result = picoclaw.cmd_git_commit("Fix the red test", task_id="fix-red-test")
    assert result["committed"] is True
    assert len(result["sha"]) >= 7
    assert "Task: fix-red-test" in result["message"]

    log = _git(git_repo, "log", "-1", "--pretty=%B").stdout
    assert "Fix the red test" in log
    assert "Task: fix-red-test" in log


def test_git_commit_without_task_id_omits_task_reference(git_repo):
    (git_repo / "a.txt").write_text("a", encoding="utf-8")
    result = picoclaw.cmd_git_commit("Just a commit")
    assert result["committed"] is True
    assert "Task:" not in result["message"]


def test_git_commit_requires_nonempty_message(git_repo):
    result = picoclaw.cmd_git_commit("")
    assert "error" in result


def test_git_commit_with_no_changes_errors_cleanly(git_repo):
    result = picoclaw.cmd_git_commit("nothing changed")
    assert "error" in result


def test_git_commit_never_pushes(git_repo, monkeypatch):
    """cmd_git_commit must never invoke git push -- assert by inspecting every subprocess.run
    call made during commit for a 'push' argument."""
    (git_repo / "a.txt").write_text("a", encoding="utf-8")
    calls: list[list[str]] = []
    real_run = subprocess.run

    def spy_run(args, *a, **kw):
        calls.append(list(args))
        return real_run(args, *a, **kw)

    monkeypatch.setattr(picoclaw.subprocess, "run", spy_run)
    picoclaw.cmd_git_commit("no push please")
    assert not any("push" in call for call in calls)


def test_git_commit_degrades_cleanly_outside_git_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(picoclaw, "PROJECT_ROOT", str(tmp_path))
    result = picoclaw.cmd_git_commit("test")
    assert "error" in result


# ── repo_search ───────────────────────────────────────────────────────────────

def test_repo_search_python_fallback_finds_matches(git_repo, monkeypatch):
    (git_repo / "module.py").write_text("def handler():\n    return TODO_MARKER\n", encoding="utf-8")
    monkeypatch.setattr(picoclaw, "_resolve_executable", lambda cmd: None if cmd == "rg" else picoclaw._resolve_executable(cmd))

    result = picoclaw.cmd_repo_search("TODO_MARKER")
    assert result["backend"] == "python-fallback"
    assert len(result["matches"]) == 1
    assert result["matches"][0]["file"].endswith("module.py")
    assert result["matches"][0]["line"] == 2


def test_repo_search_invalid_regex_errors_cleanly(git_repo, monkeypatch):
    monkeypatch.setattr(picoclaw, "_resolve_executable", lambda cmd: None if cmd == "rg" else picoclaw._resolve_executable(cmd))
    result = picoclaw.cmd_repo_search("(unclosed")
    assert "error" in result


def test_repo_search_rejects_path_escaping_project_root(git_repo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    result = picoclaw.cmd_repo_search("x", path=str(outside))
    assert "error" in result


def test_repo_search_requires_pattern(git_repo):
    result = picoclaw.cmd_repo_search("")
    assert "error" in result


def test_repo_search_skips_binary_extensions_in_fallback(git_repo, monkeypatch):
    (git_repo / "data.png").write_bytes(b"TODO_MARKER_IN_BINARY")
    (git_repo / "real.py").write_text("TODO_MARKER\n", encoding="utf-8")
    monkeypatch.setattr(picoclaw, "_resolve_executable", lambda cmd: None if cmd == "rg" else picoclaw._resolve_executable(cmd))

    result = picoclaw.cmd_repo_search("TODO_MARKER")
    files = {m["file"] for m in result["matches"]}
    assert any(f.endswith("real.py") for f in files)
    assert not any(f.endswith("data.png") for f in files)


# ── CLI subcommands ──────────────────────────────────────────────────────────

def test_cli_git_status(monkeypatch, capsys, git_repo):
    code, payload = _run(monkeypatch, capsys, ["git-status"])
    assert code == 0
    assert payload["clean"] is True


def test_cli_git_branch_then_commit(monkeypatch, capsys, git_repo):
    code, payload = _run(monkeypatch, capsys, ["git-branch", "--task-id", "cli-task"])
    assert code == 0
    assert payload["branch"] == "task/cli-task"

    (git_repo / "change.txt").write_text("x", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["git-commit", "--message", "CLI commit", "--task-id", "cli-task"])
    assert code == 0
    assert payload["committed"] is True


def test_cli_repo_search(monkeypatch, capsys, git_repo):
    (git_repo / "found.py").write_text("MARKER_XYZ\n", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["repo-search", "--pattern", "MARKER_XYZ"])
    assert code == 0
    assert len(payload["matches"]) >= 1


# ── policy classification (4-layer wiring) ──────────────────────────────────

def test_git_status_and_repo_search_are_safe():
    assert classify_tool_call("git_status", {}, POLICY) == "safe"
    assert classify_tool_call("repo_search", {"pattern": "x"}, POLICY) == "safe"


def test_repo_search_blocks_sensitive_path():
    assert classify_tool_call("repo_search", {"pattern": "x", "path": "C:/Windows/System32"}, POLICY) == "blocked"


def test_git_branch_and_git_commit_need_approval():
    assert classify_tool_call("git_branch", {"task_id": "abc"}, POLICY) == "needs_approval"
    assert classify_tool_call("git_commit", {"message": "fix"}, POLICY) == "needs_approval"


# ── _dispatch_tool mapping ───────────────────────────────────────────────────

def test_dispatch_tool_maps_git_status(git_repo):
    result = picoclaw._dispatch_tool("git_status", {}, role="developer")
    assert result["clean"] is True


def test_dispatch_tool_maps_git_branch_and_git_commit(git_repo):
    branch_result = picoclaw._dispatch_tool("git_branch", {"task_id": "dispatch-task"}, role="developer")
    assert branch_result["branch"] == "task/dispatch-task"

    (git_repo / "x.txt").write_text("x", encoding="utf-8")
    commit_result = picoclaw._dispatch_tool(
        "git_commit", {"message": "via dispatch", "task_id": "dispatch-task"}, role="developer",
    )
    assert commit_result["committed"] is True


def test_dispatch_tool_maps_repo_search(git_repo):
    (git_repo / "needle.py").write_text("FIND_ME\n", encoding="utf-8")
    result = picoclaw._dispatch_tool("repo_search", {"pattern": "FIND_ME"}, role="developer")
    assert len(result["matches"]) >= 1
