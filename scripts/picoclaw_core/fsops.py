"""
WP-08: safe batch file operations -- scan, plan (dry-run manifest), apply, undo.

Nothing is ever permanently deleted: the "delete" op in `apply()` moves files into a
per-task trash directory instead of removing them, so `undo()` can always restore the
original tree. Every operation in a manifest is applied independently -- one item's
failure (long path, a file locked by another process on Windows, etc.) is recorded on
that op and does not abort the rest of the batch (see the plan's Windows-lock risk note).

This module is pure logic over plain dicts (scan results, manifests) -- it does no manifest
file I/O itself. The CLI/tool layer (picoclaw.py) is responsible for reading/writing
`agent/tasks/<id>/fs_manifest.json` and for supplying `blocked_prefixes` from the shared
policy (agent/tool-schemas.json), which this module enforces directly on every path it
touches as a defense-in-depth check independent of the tool-classification layer.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

VALID_ACTIONS = {"organize_by_extension", "organize_by_date", "rename_pattern", "compress", "delete"}
DEFAULT_MAX_OPS_WITHOUT_CONFIRM = 200


class FsOpsError(ValueError):
    """Raised for invalid input, a blocked path, or an oversized batch without explicit
    confirmation. Per-item execution failures during apply()/undo() are NOT raised -- they
    are recorded on the individual op so the rest of the batch keeps going."""


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_blocked(path: str, blocked_prefixes: list[str] | None) -> bool:
    if not blocked_prefixes:
        return False
    normalized = str(path).replace("\\", "/").lower()
    return any(normalized.startswith(prefix.lower()) for prefix in blocked_prefixes)


def _check_not_blocked(path: str, blocked_prefixes: list[str] | None) -> None:
    if _is_blocked(path, blocked_prefixes):
        raise FsOpsError(f"Path blocked by policy: {path!r}")


def _unique_path(path: str) -> str:
    candidate = Path(path)
    if not candidate.exists():
        return str(candidate)
    stem, suffix, parent = candidate.stem, candidate.suffix, candidate.parent
    n = 1
    while True:
        alt = parent / f"{stem}_{n}{suffix}"
        if not alt.exists():
            return str(alt)
        n += 1


def scan(
    root: str,
    extensions: list[str] | None = None,
    name_pattern: str = "",
    recursive: bool = True,
    blocked_prefixes: list[str] | None = None,
    max_files: int | None = 500,
) -> dict[str, Any]:
    root_path = Path(root)
    _check_not_blocked(str(root_path), blocked_prefixes)
    if not root_path.is_dir():
        raise FsOpsError(f"Not a directory: {root}")

    wanted_exts = {e.lower().lstrip(".") for e in extensions} if extensions else None
    iterator = root_path.rglob("*") if recursive else root_path.glob("*")

    files: list[dict[str, Any]] = []
    by_extension: dict[str, int] = {}
    total_size = 0
    file_count = 0
    truncated = False
    for p in iterator:
        if not p.is_file():
            continue
        ext = p.suffix.lower().lstrip(".")
        if wanted_exts is not None and ext not in wanted_exts:
            continue
        if name_pattern and not fnmatch.fnmatch(p.name, name_pattern):
            continue
        stat = p.stat()
        file_count += 1
        by_extension[ext] = by_extension.get(ext, 0) + 1
        total_size += stat.st_size
        if max_files is None or len(files) < max_files:
            files.append({
                "path": str(p),
                "name": p.name,
                "extension": ext,
                "size_bytes": stat.st_size,
                "modified_at": int(stat.st_mtime),
            })
        else:
            truncated = True

    return {
        "root": str(root_path),
        "file_count": file_count,
        "total_size_bytes": total_size,
        "by_extension": by_extension,
        "files": files,
        "truncated": truncated,
    }


def _make_op(op_type: str, src: Any, dst: str) -> dict[str, Any]:
    before_sha256 = ""
    if op_type != "compress" and isinstance(src, str) and Path(src).is_file():
        before_sha256 = _sha256_file(src)
    return {"type": op_type, "src": src, "dst": dst, "status": "pending", "before_sha256": before_sha256}


def plan(
    root: str,
    action: str,
    *,
    extensions: list[str] | None = None,
    name_pattern: str = "",
    rename_find: str = "",
    rename_replace: str = "",
    compress_dest: str = "",
    task_id: str | None = None,
    blocked_prefixes: list[str] | None = None,
) -> dict[str, Any]:
    if action not in VALID_ACTIONS:
        raise FsOpsError(f"Invalid action: {action!r} (must be one of {sorted(VALID_ACTIONS)})")

    # max_files=None: a plan must cover every matching file, never a silently-truncated subset.
    # The cap only applies to scan() when called directly as the fs_scan tool.
    scanned = scan(root, extensions=extensions, name_pattern=name_pattern, blocked_prefixes=blocked_prefixes, max_files=None)
    files = scanned["files"]
    root_path = Path(root)
    ops: list[dict[str, Any]] = []

    if action == "organize_by_extension":
        for f in files:
            ext = f["extension"] or "no_extension"
            dst = str(root_path / ext / f["name"])
            if dst != f["path"]:
                ops.append(_make_op("move", f["path"], dst))

    elif action == "organize_by_date":
        for f in files:
            bucket = time.strftime("%Y-%m", time.localtime(f["modified_at"]))
            dst = str(root_path / bucket / f["name"])
            if dst != f["path"]:
                ops.append(_make_op("move", f["path"], dst))

    elif action == "rename_pattern":
        if not rename_find:
            raise FsOpsError("rename_pattern requires rename_find")
        for f in files:
            new_name = f["name"].replace(rename_find, rename_replace)
            if new_name != f["name"]:
                ops.append(_make_op("rename", f["path"], str(root_path / new_name)))

    elif action == "compress":
        if not compress_dest:
            raise FsOpsError("compress requires compress_dest")
        if not files:
            raise FsOpsError("No files matched to compress")
        _check_not_blocked(compress_dest, blocked_prefixes)
        ops.append(_make_op("compress", [f["path"] for f in files], compress_dest))

    elif action == "delete":
        for f in files:
            ops.append(_make_op("delete", f["path"], ""))

    for op in ops:
        if op["type"] != "compress":
            _check_not_blocked(op["src"], blocked_prefixes)
        if op["dst"]:
            _check_not_blocked(op["dst"], blocked_prefixes)

    return {
        "id": task_id or ("fsplan_" + uuid.uuid4().hex[:12]),
        "root": str(root_path),
        "action": action,
        "created_at": int(time.time() * 1000),
        "status": "planned",
        "ops": ops,
    }


def apply(
    manifest: dict[str, Any],
    trash_dir: str,
    max_ops: int = DEFAULT_MAX_OPS_WITHOUT_CONFIRM,
    confirm_large_batch: bool = False,
    blocked_prefixes: list[str] | None = None,
) -> dict[str, Any]:
    if manifest.get("status") != "planned":
        raise FsOpsError(f"Manifest is not in 'planned' state (status={manifest.get('status')!r})")

    ops = manifest.get("ops", [])
    if len(ops) > max_ops and not confirm_large_batch:
        raise FsOpsError(
            f"Manifest has {len(ops)} operations, exceeding the {max_ops}-op safety threshold; "
            "pass confirm_large_batch=True to proceed anyway"
        )

    task_trash_dir = Path(trash_dir) / manifest["id"]
    applied = 0
    failed = 0

    for op in ops:
        if op["status"] != "pending":
            continue
        if op.get("before_sha256") and isinstance(op.get("src"), str) and Path(op["src"]).is_file():
            if _sha256_file(op["src"]) != op["before_sha256"]:
                op["status"] = "failed"
                op["error"] = "stale: file changed after plan"
                failed += 1
                continue
        try:
            if op["type"] == "move":
                _check_not_blocked(op["src"], blocked_prefixes)
                _check_not_blocked(op["dst"], blocked_prefixes)
                Path(op["dst"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(op["src"], op["dst"])
            elif op["type"] == "rename":
                _check_not_blocked(op["src"], blocked_prefixes)
                _check_not_blocked(op["dst"], blocked_prefixes)
                Path(op["dst"]).parent.mkdir(parents=True, exist_ok=True)
                os.rename(op["src"], op["dst"])
            elif op["type"] == "compress":
                _check_not_blocked(op["dst"], blocked_prefixes)
                Path(op["dst"]).parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(op["dst"], "w", zipfile.ZIP_DEFLATED) as zf:
                    for src_file in op["src"]:
                        zf.write(src_file, arcname=Path(src_file).name)
            elif op["type"] == "delete":
                _check_not_blocked(op["src"], blocked_prefixes)
                task_trash_dir.mkdir(parents=True, exist_ok=True)
                trash_dst = _unique_path(str(task_trash_dir / Path(op["src"]).name))
                shutil.move(op["src"], trash_dst)
                op["dst"] = trash_dst
            else:
                raise FsOpsError(f"Unknown op type: {op['type']!r}")
            op["status"] = "done"
            applied += 1
        except Exception as e:
            op["status"] = "failed"
            op["error"] = str(e)
            failed += 1

    manifest["status"] = "applied"
    manifest["applied_at"] = int(time.time() * 1000)
    manifest["applied_count"] = applied
    manifest["failed_count"] = failed
    return manifest


def undo(manifest: dict[str, Any]) -> dict[str, Any]:
    if manifest.get("status") != "applied":
        raise FsOpsError(f"Manifest is not in 'applied' state (status={manifest.get('status')!r}); nothing to undo")

    undone = 0
    undo_failed = 0

    for op in reversed(manifest.get("ops", [])):
        if op["status"] != "done":
            continue
        try:
            if op["type"] in ("move", "rename", "delete"):
                Path(op["src"]).parent.mkdir(parents=True, exist_ok=True)
                dst_parent = Path(op["dst"]).parent
                shutil.move(op["dst"], op["src"])
                if op.get("before_sha256"):
                    op["restore_verified"] = _sha256_file(op["src"]) == op["before_sha256"]
                try:
                    dst_parent.rmdir()  # best-effort: only succeeds if now empty (e.g. an organize_by_* bucket)
                except OSError:
                    pass
            elif op["type"] == "compress":
                if Path(op["dst"]).is_file():
                    os.remove(op["dst"])
            op["status"] = "undone"
            undone += 1
        except Exception as e:
            op["status"] = "undo_failed"
            op["error"] = str(e)
            undo_failed += 1

    manifest["status"] = "undone"
    manifest["undone_at"] = int(time.time() * 1000)
    manifest["undone_count"] = undone
    manifest["undo_failed_count"] = undo_failed
    return manifest


def default_manifest_path(task_id: str, tasks_dir: str) -> str:
    return str(Path(tasks_dir) / task_id / "fs_manifest.json")
