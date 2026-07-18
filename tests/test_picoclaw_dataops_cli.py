"""Tests for WP-11: picoclaw.py's data_read/data_stats/data_plot tools -- the 4-layer policy
wiring (tool-schemas.json classification), `_dispatch_tool` mapping to `cmd_data_*`, and the
`data-read`/`data-stats`/`data-plot` CLI subcommands.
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


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


POLICY = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))["policy"]


# ── policy classification (4-layer wiring) ──────────────────────────────────

def test_data_read_and_data_stats_are_safe():
    assert classify_tool_call("data_read", {"path": "C:/toneclaw/data.csv"}, POLICY) == "safe"
    assert classify_tool_call("data_stats", {"path": "C:/toneclaw/data.csv"}, POLICY) == "safe"


def test_data_read_blocks_sensitive_system_paths():
    assert classify_tool_call("data_read", {"path": "C:/Windows/System32/hosts"}, POLICY) == "blocked"
    assert classify_tool_call("data_stats", {"path": "/etc/shadow"}, POLICY) == "blocked"


def test_data_plot_needs_approval():
    assert classify_tool_call("data_plot", {"path": "d.csv", "out_path": "C:/toneclaw/out.svg"}, POLICY) == "needs_approval"


def test_data_plot_blocks_writing_to_sensitive_system_paths():
    assert classify_tool_call("data_plot", {"path": "d.csv", "out_path": "C:/Windows/out.svg"}, POLICY) == "blocked"


# ── _dispatch_tool mapping ───────────────────────────────────────────────────

def test_dispatch_tool_maps_data_read(tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    result = picoclaw._dispatch_tool("data_read", {"path": str(csv_path)}, role="developer")
    assert result["row_count"] == 2
    assert result["columns"] == ["a", "b"]


def test_dispatch_tool_maps_data_stats(tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("value\n1\n2\n3\n", encoding="utf-8")
    result = picoclaw._dispatch_tool("data_stats", {"path": str(csv_path)}, role="developer")
    assert result["columns"]["value"]["type"] == "numeric"


def test_dispatch_tool_maps_data_plot(tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x,y\n1,1\n2,4\n3,9\n", encoding="utf-8")
    out_path = tmp_path / "plot.svg"
    result = picoclaw._dispatch_tool(
        "data_plot", {"path": str(csv_path), "x_key": "x", "y_key": "y", "out_path": str(out_path)},
        role="developer",
    )
    assert result["path"] == str(out_path)
    assert out_path.is_file()
    assert pathlib.Path(result["generator_script"]).is_file()


def test_dispatch_tool_unknown_returns_error():
    result = picoclaw._dispatch_tool("not_a_real_tool", {}, role="developer")
    assert "error" in result


# ── CLI subcommands ──────────────────────────────────────────────────────────

def test_cli_data_read(monkeypatch, capsys, tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("name,age\nAlice,30\nBob,25\n", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["data-read", "--path", str(csv_path)])
    assert code == 0
    assert payload["row_count"] == 2
    assert payload["format"] == "csv"


def test_cli_data_read_missing_file_errors_cleanly(monkeypatch, capsys, tmp_path):
    code, payload = _run(monkeypatch, capsys, ["data-read", "--path", str(tmp_path / "nope.csv")])
    assert code == 0  # CLI itself always exits 0; the dataset error is inside the JSON payload
    assert "error" in payload


def test_cli_data_stats(monkeypatch, capsys, tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("value\n10\n20\n30\n", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["data-stats", "--path", str(csv_path)])
    assert code == 0
    assert payload["columns"]["value"]["mean"] == pytest.approx(20.0)


def test_cli_data_plot(monkeypatch, capsys, tmp_path):
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("x,y\n1,2\n2,4\n3,6\n", encoding="utf-8")
    out_path = tmp_path / "plot.svg"
    code, payload = _run(
        monkeypatch, capsys,
        ["data-plot", "--path", str(csv_path), "--x-key", "x", "--y-key", "y", "--out-path", str(out_path)],
    )
    assert code == 0
    assert out_path.is_file()
    assert payload["backend"] == "svg-fallback"


def test_cli_data_read_with_max_rows(monkeypatch, capsys, tmp_path):
    csv_path = tmp_path / "data.csv"
    lines = ["id"] + [str(i) for i in range(50)]
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["data-read", "--path", str(csv_path), "--max-rows", "5"])
    assert code == 0
    assert payload["row_count"] == 5
    assert payload["truncated"] is True
