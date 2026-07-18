"""
WP-41: local, manual, verifiable backup of agent/ (mutable data + scientific databases).

Copies the folders/files that must never be lost -- history/, memory/, sessions/ (if it
exists), drafts/, telemetry_v1/, science/ (provenance.db + calculations.db, WP-24/WP-26),
and dora_gateway.db -- into a timestamped backup directory outside agent/ (never inside it,
so an agent/ wipe, e.g. the WP-32 uninstall risk, can't take the backup down with it).

SQLite files are copied via sqlite3's `backup()` API rather than a plain file copy, so a
database that is mid-write when the backup runs still yields a consistent copy instead of a
torn one. Everything else is copied directly. No scheduling, retention, or cloud upload here
by design (out of scope per the plan) -- this is a manual, one-shot, verifiable snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

BACKUP_DIR_ITEMS = ("history", "memory", "sessions", "drafts", "telemetry_v1", "science")
BACKUP_FILE_ITEMS = ("dora_gateway.db",)
IGNORED_DIR_NAMES = {"trash", "__pycache__", ".git"}
DEFAULT_OUTPUT_DIR = str(Path.home() / "Documents" / "dora-backups")
MANIFEST_NAME = "manifest.json"


class BackupError(ValueError):
    """Raised for a missing/invalid agent_dir, an output_dir that resolves inside agent_dir,
    or a backup_dir that has no manifest.json to verify against."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_within(path: Path, ancestor: Path) -> bool:
    try:
        path.resolve().relative_to(ancestor.resolve())
        return True
    except ValueError:
        return False


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".db":
        src_conn = sqlite3.connect(str(src))
        dst_conn = sqlite3.connect(str(dst))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
    else:
        shutil.copy2(src, dst)


def _iter_source_files(agent_dir: Path):
    for name in BACKUP_DIR_ITEMS:
        root = agent_dir / name
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in IGNORED_DIR_NAMES]
            for filename in filenames:
                yield Path(dirpath) / filename
    for name in BACKUP_FILE_ITEMS:
        f = agent_dir / name
        if f.is_file():
            yield f


def create_backup(agent_dir: str, output_dir: str | None = None) -> dict[str, Any]:
    agent_path = Path(agent_dir)
    if not agent_path.is_dir():
        raise BackupError(f"agent_dir not found: {agent_dir}")

    out_root = Path(output_dir) if output_dir else Path(DEFAULT_OUTPUT_DIR)
    if _is_within(out_root, agent_path):
        raise BackupError(f"output_dir must not be inside agent_dir: {output_dir}")

    backup_id = f"backup-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    backup_dir = out_root / backup_id
    backup_dir.mkdir(parents=True)

    items: list[dict[str, Any]] = []
    total_size = 0
    for src in _iter_source_files(agent_path):
        rel_path = src.relative_to(agent_path).as_posix()
        dst = backup_dir / rel_path
        _copy_file(src, dst)
        size_bytes = dst.stat().st_size
        items.append({"rel_path": rel_path, "sha256": _sha256_file(dst), "size_bytes": size_bytes})
        total_size += size_bytes

    manifest = {
        "id": backup_id,
        "created_at": int(time.time() * 1000),
        "agent_dir": str(agent_path),
        "backup_dir": str(backup_dir),
        "file_count": len(items),
        "total_size_bytes": total_size,
        "items": items,
    }
    with open(backup_dir / MANIFEST_NAME, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    return manifest


def verify_backup(backup_dir: str) -> dict[str, Any]:
    backup_path = Path(backup_dir)
    manifest_path = backup_path / MANIFEST_NAME
    if not manifest_path.is_file():
        raise BackupError(f"Not a backup directory (no {MANIFEST_NAME}): {backup_dir}")

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    mismatches: list[str] = []
    missing: list[str] = []
    for item in manifest.get("items", []):
        file_path = backup_path / item["rel_path"]
        if not file_path.is_file():
            missing.append(item["rel_path"])
        elif _sha256_file(file_path) != item["sha256"]:
            mismatches.append(item["rel_path"])

    return {
        "ok": not mismatches and not missing,
        "backup_dir": str(backup_path),
        "id": manifest.get("id"),
        "checked": len(manifest.get("items", [])),
        "mismatches": mismatches,
        "missing": missing,
    }


def list_backups(output_dir: str | None = None) -> list[dict[str, Any]]:
    out_root = Path(output_dir) if output_dir else Path(DEFAULT_OUTPUT_DIR)
    if not out_root.is_dir():
        return []

    summaries: list[dict[str, Any]] = []
    for entry in out_root.iterdir():
        manifest_path = entry / MANIFEST_NAME
        if not entry.is_dir() or not manifest_path.is_file():
            continue
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        summaries.append({
            "id": manifest.get("id", entry.name),
            "created_at": manifest.get("created_at", 0),
            "backup_dir": str(entry),
            "file_count": manifest.get("file_count", 0),
            "total_size_bytes": manifest.get("total_size_bytes", 0),
        })
    summaries.sort(key=lambda s: s["created_at"], reverse=True)
    return summaries
