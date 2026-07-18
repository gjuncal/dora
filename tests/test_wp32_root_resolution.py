"""Tests for WP-32: self-sufficient installed app root resolution.

Covers picoclaw._project_root() -- the resolver used to locate agent/ (schemas,
prompts, configs) both from source and from a frozen (PyInstaller) sidecar, with
or without the dev repo's src-tauri/ marker alongside it.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


def _make_agent_dir(root: pathlib.Path) -> None:
    agent_dir = root / "agent"
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "tool-schemas.json").write_text("{}", encoding="utf-8")


@pytest.fixture(autouse=True)
def _clear_toneclaw_root_env(monkeypatch):
    monkeypatch.delenv("TONECLAW_ROOT", raising=False)


def test_project_root_finds_installed_tree_without_src_tauri(tmp_path, monkeypatch):
    """Installed app: <root>/agent/tool-schemas.json exists, no src-tauri/ anywhere."""
    root = tmp_path / "Programs" / "Dora"
    _make_agent_dir(root)
    exe = root / "binaries" / "picoclaw.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"")

    monkeypatch.setattr(picoclaw.sys, "frozen", True, raising=False)
    monkeypatch.setattr(picoclaw.sys, "executable", str(exe))

    assert picoclaw._project_root() == str(root)


def test_project_root_finds_level_zero(tmp_path, monkeypatch):
    """Bug fixed by WP-32: exe living directly in <root>/ (no nesting) must resolve."""
    root = tmp_path / "Dora"
    _make_agent_dir(root)
    exe = root / "picoclaw.exe"
    exe.write_bytes(b"")

    monkeypatch.setattr(picoclaw.sys, "frozen", True, raising=False)
    monkeypatch.setattr(picoclaw.sys, "executable", str(exe))

    assert picoclaw._project_root() == str(root)


def test_project_root_prefers_dev_repo_with_src_tauri(tmp_path, monkeypatch):
    """Dev repo checkout: agent/ + src-tauri/ side by side -- must resolve to it."""
    root = tmp_path / "toneclaw"
    _make_agent_dir(root)
    (root / "src-tauri").mkdir()
    exe = root / "src-tauri" / "target" / "debug" / "binaries" / "picoclaw.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"")

    monkeypatch.setattr(picoclaw.sys, "frozen", True, raising=False)
    monkeypatch.setattr(picoclaw.sys, "executable", str(exe))

    assert picoclaw._project_root() == str(root)


def test_project_root_toneclaw_root_env_has_absolute_precedence(tmp_path, monkeypatch):
    """TONECLAW_ROOT wins even when a perfectly valid tree exists elsewhere."""
    real_root = tmp_path / "Dora"
    _make_agent_dir(real_root)
    exe = real_root / "picoclaw.exe"
    exe.write_bytes(b"")

    override_root = tmp_path / "override"
    override_root.mkdir()

    monkeypatch.setattr(picoclaw.sys, "frozen", True, raising=False)
    monkeypatch.setattr(picoclaw.sys, "executable", str(exe))
    monkeypatch.setenv("TONECLAW_ROOT", str(override_root))

    assert picoclaw._project_root() == str(override_root)


def test_project_root_falls_back_to_cwd_when_nothing_found(tmp_path, monkeypatch):
    exe = tmp_path / "a" / "b" / "c" / "picoclaw.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"")

    monkeypatch.setattr(picoclaw.sys, "frozen", True, raising=False)
    monkeypatch.setattr(picoclaw.sys, "executable", str(exe))
    monkeypatch.chdir(tmp_path)

    assert picoclaw._project_root() == str(tmp_path)


def test_apply_env_file_does_not_override_existing_env(tmp_path, monkeypatch):
    monkeypatch.delenv("SOME_WP32_TEST_VAR", raising=False)
    monkeypatch.setenv("SOME_WP32_TEST_VAR", "from-real-env")
    env_file = tmp_path / "env.defaults"
    env_file.write_text("SOME_WP32_TEST_VAR=from-file\n", encoding="utf-8")

    picoclaw._apply_env_file(str(env_file))

    assert picoclaw.os.environ["SOME_WP32_TEST_VAR"] == "from-real-env"


def test_apply_env_file_fills_unset_var(tmp_path, monkeypatch):
    monkeypatch.delenv("SOME_OTHER_WP32_TEST_VAR", raising=False)
    env_file = tmp_path / "env.defaults"
    env_file.write_text("SOME_OTHER_WP32_TEST_VAR=default-value\n", encoding="utf-8")

    picoclaw._apply_env_file(str(env_file))

    assert picoclaw.os.environ["SOME_OTHER_WP32_TEST_VAR"] == "default-value"
    del picoclaw.os.environ["SOME_OTHER_WP32_TEST_VAR"]
