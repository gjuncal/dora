"""Tests for WP-00B (build freshness, git-optional): scripts/gen_build_info.py."""

from __future__ import annotations

import importlib
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_build_info  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402


@pytest.fixture
def fake_scripts_dir(tmp_path, monkeypatch):
    scripts_dir = tmp_path / "scripts"
    (scripts_dir / "picoclaw_core").mkdir(parents=True)
    (scripts_dir / "dora_core").mkdir(parents=True)
    (scripts_dir / "picoclaw.py").write_text("print('a')\n", encoding="utf-8")
    (scripts_dir / "picoclaw_core" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (scripts_dir / "dora_core" / "tasks.py").write_text("y = 2\n", encoding="utf-8")
    # A __pycache__ file must never affect the hash.
    pycache = scripts_dir / "__pycache__"
    pycache.mkdir()
    (pycache / "picoclaw.cpython-312.pyc").write_bytes(b"junk")

    monkeypatch.setattr(gen_build_info, "SCRIPTS_DIR", scripts_dir)
    monkeypatch.setattr(gen_build_info, "BUILD_INFO_PATH", scripts_dir / "_build_info.py")
    monkeypatch.setattr(gen_build_info, "ENV_PATH", tmp_path / ".env.production.local")
    return scripts_dir


def test_compute_source_sha256_is_deterministic(fake_scripts_dir):
    first = gen_build_info.compute_source_sha256()
    second = gen_build_info.compute_source_sha256()
    assert first == second
    assert len(first) == 64  # hex sha256


def test_compute_source_sha256_ignores_pycache(fake_scripts_dir):
    before = gen_build_info.compute_source_sha256()
    (fake_scripts_dir / "__pycache__" / "extra.pyc").write_bytes(b"more junk")
    after = gen_build_info.compute_source_sha256()
    assert before == after


def test_compute_source_sha256_changes_when_source_changes(fake_scripts_dir):
    before = gen_build_info.compute_source_sha256()
    (fake_scripts_dir / "picoclaw_core" / "mod.py").write_text("x = 2\n", encoding="utf-8")
    after = gen_build_info.compute_source_sha256()
    assert before != after


def test_iter_source_files_is_sorted_by_relative_path(fake_scripts_dir):
    """compute_source_sha256() feeds off this order, so the hash must not depend on
    filesystem/glob iteration order -- only on this explicit sort.
    """
    files = gen_build_info._iter_source_files()
    rel_paths = [p.relative_to(fake_scripts_dir).as_posix() for p in files]
    assert rel_paths == sorted(rel_paths)
    assert "__pycache__" not in " ".join(rel_paths)


def test_git_hash_returns_empty_string_on_failure(monkeypatch):
    import subprocess

    def boom(*_a, **_k):
        raise OSError("git not found")

    monkeypatch.setattr(subprocess, "run", boom)
    assert gen_build_info._git_hash() == ""


def test_write_build_info_writes_python_and_env_files(fake_scripts_dir, tmp_path):
    info = gen_build_info.write_build_info()

    build_info_path = fake_scripts_dir / "_build_info.py"
    assert build_info_path.exists()
    contents = build_info_path.read_text(encoding="utf-8")
    assert info["source_sha256"] in contents
    assert "SOURCE_SHA256" in contents
    assert "BUILT_AT" in contents
    assert "GIT_HASH" in contents

    env_path = tmp_path / ".env.production.local"
    assert env_path.exists()
    assert env_path.read_text(encoding="utf-8").strip() == f"NEXT_PUBLIC_SOURCE_SHA256={info['source_sha256']}"


def test_picoclaw_falls_back_to_unknown_build_info_when_source_has_no_build_info_file(monkeypatch):
    # scripts/_build_info.py is gitignored and only generated at build:sidecars time. Rather than
    # relying on it happening to be absent on this machine, force the `from _build_info import
    # ...` in picoclaw.py to fail: setting a name to None in sys.modules makes the import system
    # re-raise ImportError immediately (documented CPython behavior), regardless of whether a
    # real built sidecar with _build_info.py present would otherwise succeed.
    monkeypatch.setitem(sys.modules, "_build_info", None)
    try:
        reloaded = importlib.reload(picoclaw)
        assert reloaded.SOURCE_SHA256 == "unknown"
        assert reloaded.BUILT_AT == ""
        assert reloaded.GIT_HASH == ""
    finally:
        monkeypatch.undo()
        importlib.reload(picoclaw)  # restore real module state for other tests


def test_cmd_status_includes_build_field():
    status = picoclaw.cmd_status()
    assert status["build"] == {
        "source_sha256": picoclaw.SOURCE_SHA256,
        "built_at": picoclaw.BUILT_AT,
        "git_hash": picoclaw.GIT_HASH,
    }
