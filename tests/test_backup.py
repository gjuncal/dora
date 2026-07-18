"""Tests for WP-41: scripts/picoclaw_core/backup.py (local backup/verify of agent/)."""

from __future__ import annotations

import pathlib
import sqlite3
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.backup import BackupError, create_backup, list_backups, verify_backup  # type: ignore  # noqa: E402


def _make_agent_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    agent_dir = tmp_path / "agent"
    (agent_dir / "history").mkdir(parents=True)
    (agent_dir / "history" / "developer.jsonl").write_text('{"role": "user", "text": "hi"}\n', encoding="utf-8")
    (agent_dir / "memory").mkdir()
    (agent_dir / "memory" / "notes.md").write_text("# notes\n", encoding="utf-8")
    (agent_dir / "drafts").mkdir()
    (agent_dir / "drafts" / "draft1.txt").write_text("draft", encoding="utf-8")
    (agent_dir / "trash").mkdir()
    (agent_dir / "trash" / "deleted.txt").write_text("should be ignored", encoding="utf-8")
    (agent_dir / "science").mkdir()

    con = sqlite3.connect(str(agent_dir / "science" / "provenance.db"))
    con.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, kind TEXT)")
    con.execute("INSERT INTO records (kind) VALUES ('structure')")
    con.commit()
    con.close()

    con = sqlite3.connect(str(agent_dir / "dora_gateway.db"))
    con.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()

    return agent_dir


def test_create_backup_copies_expected_items_and_skips_trash(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    output_dir = tmp_path / "backups"

    manifest = create_backup(str(agent_dir), str(output_dir))

    rel_paths = {item["rel_path"] for item in manifest["items"]}
    assert "history/developer.jsonl" in rel_paths
    assert "memory/notes.md" in rel_paths
    assert "drafts/draft1.txt" in rel_paths
    assert "science/provenance.db" in rel_paths
    assert "dora_gateway.db" in rel_paths
    assert not any(p.startswith("trash/") for p in rel_paths)
    assert manifest["file_count"] == len(manifest["items"])

    backup_dir = pathlib.Path(manifest["backup_dir"])
    assert (backup_dir / "manifest.json").is_file()
    assert (backup_dir / "science" / "provenance.db").is_file()


def test_verify_backup_ok_on_fresh_backup(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    manifest = create_backup(str(agent_dir), str(tmp_path / "backups"))

    result = verify_backup(manifest["backup_dir"])

    assert result["ok"] is True
    assert result["mismatches"] == []
    assert result["missing"] == []
    assert result["checked"] == manifest["file_count"]


def test_verify_backup_detects_tampered_file(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    manifest = create_backup(str(agent_dir), str(tmp_path / "backups"))

    tampered = pathlib.Path(manifest["backup_dir"]) / "memory" / "notes.md"
    tampered.write_text("tampered content", encoding="utf-8")

    result = verify_backup(manifest["backup_dir"])

    assert result["ok"] is False
    assert "memory/notes.md" in result["mismatches"]


def test_verify_backup_detects_missing_file(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    manifest = create_backup(str(agent_dir), str(tmp_path / "backups"))

    (pathlib.Path(manifest["backup_dir"]) / "drafts" / "draft1.txt").unlink()

    result = verify_backup(manifest["backup_dir"])

    assert result["ok"] is False
    assert "drafts/draft1.txt" in result["missing"]


def test_verify_backup_requires_manifest(tmp_path):
    not_a_backup = tmp_path / "not-a-backup"
    not_a_backup.mkdir()
    with pytest.raises(BackupError):
        verify_backup(str(not_a_backup))


def test_sqlite_db_open_during_backup_copies_intact(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    db_path = agent_dir / "science" / "provenance.db"

    # Keep a connection open with an uncommitted write in flight while backing up.
    live_conn = sqlite3.connect(str(db_path))
    live_conn.execute("INSERT INTO records (kind) VALUES ('calculation')")
    live_conn.commit()

    try:
        manifest = create_backup(str(agent_dir), str(tmp_path / "backups"))
    finally:
        live_conn.close()

    copied_db = pathlib.Path(manifest["backup_dir"]) / "science" / "provenance.db"
    check_conn = sqlite3.connect(str(copied_db))
    try:
        assert check_conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        rows = check_conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        assert rows == 2
    finally:
        check_conn.close()

    result = verify_backup(manifest["backup_dir"])
    assert result["ok"] is True


def test_create_backup_rejects_output_dir_inside_agent_dir(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    with pytest.raises(BackupError):
        create_backup(str(agent_dir), str(agent_dir / "inner-backups"))


def test_create_backup_requires_existing_agent_dir(tmp_path):
    with pytest.raises(BackupError):
        create_backup(str(tmp_path / "nope"), str(tmp_path / "backups"))


def test_list_backups_empty_when_output_dir_missing(tmp_path):
    assert list_backups(str(tmp_path / "no-such-dir")) == []


def test_list_backups_sorted_newest_first(tmp_path):
    agent_dir = _make_agent_dir(tmp_path)
    output_dir = tmp_path / "backups"

    first = create_backup(str(agent_dir), str(output_dir))
    second = create_backup(str(agent_dir), str(output_dir))

    backups = list_backups(str(output_dir))

    assert len(backups) == 2
    assert {b["id"] for b in backups} == {first["id"], second["id"]}
    assert backups[0]["created_at"] >= backups[1]["created_at"]
