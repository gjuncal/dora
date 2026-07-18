"""Tests for scripts/evalclaw.py's CLI wiring, including a regression test for a real crash:
a role-behavior eval run wrote its markdown report fine but then crashed printing the final JSON
summary to a Windows console using a legacy codepage (cp1252) that can't encode every Unicode
character a real model response can contain (this one had an emoji).
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import evalclaw  # type: ignore  # noqa: E402


def test_print_json_handles_emoji_without_crashing(capsys):
    # On this test runner's stdout this may just print normally (UTF-8 capture), which is fine --
    # the real regression is exercised explicitly below by forcing the UnicodeEncodeError path.
    evalclaw._print_json({"response": "MXenes are 2D materials \U0001f534"})
    captured = capsys.readouterr()
    assert "MXenes" in captured.out


def test_print_json_falls_back_when_console_cannot_encode(monkeypatch, capsys):
    """Forces the exact failure mode observed in real testing: print() raises UnicodeEncodeError
    (as it does on a cp1252 Windows console for U+1F534), and _print_json must recover by writing
    UTF-8 bytes directly instead of propagating the crash.
    """
    import builtins

    real_print = builtins.print

    def flaky_print(*args, **kwargs):
        raise UnicodeEncodeError("charmap", "\U0001f534", 0, 1, "character maps to <undefined>")

    monkeypatch.setattr(builtins, "print", flaky_print)
    # _print_json should not raise even though print() always fails here.
    evalclaw._print_json({"response": "MXenes are 2D materials \U0001f534"})
    monkeypatch.setattr(builtins, "print", real_print)


def test_run_command_missing_cases_file_returns_empty_summary(tmp_path):
    code = evalclaw.main(["run", "--cases", str(tmp_path / "nope.jsonl")])
    assert code == 0  # no cases -> nothing failed


def test_role_behavior_command_missing_cases_file_errors_cleanly(capsys):
    code = evalclaw.main(["role-behavior", "--cases", "does/not/exist.jsonl", "--model", "m"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert "error" in payload


def test_no_command_prints_help_and_errors():
    code = evalclaw.main([])
    assert code == 2
