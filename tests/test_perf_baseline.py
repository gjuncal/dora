"""Tests for scripts/perf_baseline.py (WP-01): mocked subprocess, no real sidecars."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import perf_baseline  # noqa: E402


class FakeProc:
    def __init__(self, returncode: int = 0, stdout: str = "{}", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_run_factory(stdout: str = "{}", returncode: int = 0):
    def fake_run(cmd, **kwargs):
        return FakeProc(returncode=returncode, stdout=stdout)

    return fake_run


@pytest.fixture
def fake_binaries(tmp_path, monkeypatch):
    bin_dir = tmp_path / "binaries"
    bin_dir.mkdir()
    for name in perf_baseline.SIDECARS:
        (bin_dir / f"{name}{perf_baseline.BIN_SUFFIX}").write_text("stub")
    monkeypatch.setattr(perf_baseline, "BINARIES_DIR", bin_dir)
    return bin_dir


def test_percentile_basic():
    assert perf_baseline._percentile([1, 2, 3, 4, 5], 50) == 3
    assert perf_baseline._percentile([], 50) == 0.0


def test_human_size():
    assert perf_baseline._human_size(512) == "512.0B"
    assert perf_baseline._human_size(2048) == "2.0KB"


def test_time_samples_uses_subprocess(monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    result = perf_baseline._time_samples(["fakecmd", "--version"], samples=3, timeout=5)
    assert len(result["samples_ms"]) == 3
    assert result["cold_ms"] is not None
    assert result["p50_ms"] is not None
    assert result["errors"] == []


def test_time_samples_records_errors(monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory(returncode=1, stdout="boom"))
    result = perf_baseline._time_samples(["fakecmd"], samples=2, timeout=5)
    assert len(result["errors"]) == 2


def test_measure_sidecar_versions_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(perf_baseline, "BINARIES_DIR", tmp_path)
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    results = perf_baseline.measure_sidecar_versions(samples=2)
    assert all("error" in v for v in results.values())
    assert set(results.keys()) == set(perf_baseline.SIDECARS)


def test_measure_sidecar_versions_with_binaries(fake_binaries, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    results = perf_baseline.measure_sidecar_versions(samples=2)
    for name in perf_baseline.SIDECARS:
        assert "error" not in results[name]
        assert len(results[name]["samples_ms"]) == 2


def test_collect_baseline_skip_slow(fake_binaries, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    record = perf_baseline.collect_baseline(samples=2, skip_slow=True)
    assert "sidecar_versions" in record
    assert "sizes" in record
    assert "telemetry_summary" not in record
    assert "minirag_query" not in record
    assert record["duration_s"] >= 0


def test_collect_baseline_full_is_json_serializable(fake_binaries, monkeypatch):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    record = perf_baseline.collect_baseline(samples=2, skip_slow=False)
    assert "telemetry_summary" in record
    assert "minirag_query" in record
    json.dumps(record)  # must not raise


def test_append_jsonl_and_render_markdown(fake_binaries, monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", _fake_run_factory())
    agent_dir = tmp_path / "agent"
    telemetry_dir = agent_dir / "telemetry_v1"
    monkeypatch.setattr(perf_baseline, "AGENT_DIR", agent_dir)
    monkeypatch.setattr(perf_baseline, "TELEMETRY_DIR", telemetry_dir)
    monkeypatch.setattr(perf_baseline, "BASELINE_JSONL", telemetry_dir / "perf_baseline.jsonl")

    record = perf_baseline.collect_baseline(samples=2, skip_slow=True)
    perf_baseline.append_jsonl(record)

    assert perf_baseline.BASELINE_JSONL.exists()
    lines = perf_baseline.BASELINE_JSONL.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["samples"] == 2

    md = perf_baseline.render_markdown(record)
    assert "Baseline de performance" in md
    assert "picoclaw" in md

    # A second run appends rather than overwrites.
    perf_baseline.append_jsonl(record)
    lines_after = perf_baseline.BASELINE_JSONL.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines_after) == 2
