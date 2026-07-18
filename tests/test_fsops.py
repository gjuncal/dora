"""Tests for WP-08: scripts/picoclaw_core/fsops.py (batch file ops with dry-run + undo)."""

from __future__ import annotations

import hashlib
import pathlib
import sys
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.fsops import FsOpsError, apply, plan, scan, undo  # type: ignore  # noqa: E402


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_files(root: pathlib.Path, spec: dict[str, str]) -> None:
    for name, content in spec.items():
        (root / name).write_text(content, encoding="utf-8")


# ── scan ─────────────────────────────────────────────────────────────────────

def test_scan_lists_files_with_stats(tmp_path):
    _make_files(tmp_path, {"a.txt": "hello", "b.jpg": "binary-ish", "c.txt": "world"})
    result = scan(str(tmp_path))
    assert result["file_count"] == 3
    assert result["by_extension"] == {"txt": 2, "jpg": 1}
    assert result["total_size_bytes"] == sum(len(v) for v in ["hello", "binary-ish", "world"])


def test_scan_filters_by_extension(tmp_path):
    _make_files(tmp_path, {"a.txt": "x", "b.jpg": "y"})
    result = scan(str(tmp_path), extensions=["txt"])
    assert result["file_count"] == 1
    assert result["files"][0]["name"] == "a.txt"


def test_scan_filters_by_name_pattern(tmp_path):
    _make_files(tmp_path, {"report_2024.csv": "x", "notes.txt": "y"})
    result = scan(str(tmp_path), name_pattern="report_*.csv")
    assert result["file_count"] == 1


def test_scan_requires_existing_directory(tmp_path):
    with pytest.raises(FsOpsError):
        scan(str(tmp_path / "nope"))


def test_scan_blocks_sensitive_root(tmp_path):
    with pytest.raises(FsOpsError):
        scan("C:/Windows/System32", blocked_prefixes=["c:/windows"])


def test_scan_caps_file_list_but_keeps_full_aggregates(tmp_path):
    _make_files(tmp_path, {f"f{i}.txt": str(i) for i in range(10)})
    result = scan(str(tmp_path), max_files=3)
    assert result["file_count"] == 10  # full aggregate, not capped
    assert sum(result["by_extension"].values()) == 10
    assert len(result["files"]) == 3  # only the individual entries are capped
    assert result["truncated"] is True


def test_scan_max_files_none_disables_the_cap(tmp_path):
    _make_files(tmp_path, {f"f{i}.txt": str(i) for i in range(10)})
    result = scan(str(tmp_path), max_files=None)
    assert len(result["files"]) == 10
    assert result["truncated"] is False


def test_plan_is_never_truncated_by_the_scan_cap(tmp_path):
    _make_files(tmp_path, {f"f{i}.txt": str(i) for i in range(600)})  # > default max_files=500
    manifest = plan(str(tmp_path), "organize_by_extension")
    assert len(manifest["ops"]) == 600


# ── plan ─────────────────────────────────────────────────────────────────────

def test_plan_organize_by_extension(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2", "c.jpg": "3"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    assert manifest["status"] == "planned"
    assert len(manifest["ops"]) == 3
    dsts = {op["dst"] for op in manifest["ops"]}
    assert str(tmp_path / "txt" / "a.txt") in dsts
    assert str(tmp_path / "jpg" / "c.jpg") in dsts
    assert all(op["type"] == "move" and op["status"] == "pending" for op in manifest["ops"])
    assert all(len(op["before_sha256"]) == 64 for op in manifest["ops"])


def test_plan_rename_pattern(tmp_path):
    _make_files(tmp_path, {"draft_report.txt": "x", "final.txt": "y"})
    manifest = plan(str(tmp_path), "rename_pattern", rename_find="draft_", rename_replace="")
    assert len(manifest["ops"]) == 1
    assert manifest["ops"][0]["dst"] == str(tmp_path / "report.txt")


def test_plan_compress(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    dest = str(tmp_path / "archive.zip")
    manifest = plan(str(tmp_path), "compress", compress_dest=dest)
    assert len(manifest["ops"]) == 1
    op = manifest["ops"][0]
    assert op["type"] == "compress"
    assert set(op["src"]) == {str(tmp_path / "a.txt"), str(tmp_path / "b.txt")}
    assert op["dst"] == dest


def test_plan_compress_requires_dest(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    with pytest.raises(FsOpsError):
        plan(str(tmp_path), "compress")


def test_plan_delete_produces_delete_ops(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    manifest = plan(str(tmp_path), "delete")
    assert len(manifest["ops"]) == 2
    assert all(op["type"] == "delete" for op in manifest["ops"])


def test_plan_invalid_action_raises(tmp_path):
    with pytest.raises(FsOpsError):
        plan(str(tmp_path), "not_a_real_action")


def test_plan_blocks_ops_touching_sensitive_paths(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    with pytest.raises(FsOpsError):
        plan(str(tmp_path), "compress", compress_dest="C:/Windows/evil.zip", blocked_prefixes=["c:/windows"])


# ── apply ─────────────────────────────────────────────────────────────────────

def test_apply_organize_by_extension_moves_files(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.jpg": "2"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    trash_dir = tmp_path / "trash"
    result = apply(manifest, str(trash_dir))

    assert result["status"] == "applied"
    assert result["applied_count"] == 2
    assert result["failed_count"] == 0
    assert (tmp_path / "txt" / "a.txt").is_file()
    assert (tmp_path / "jpg" / "b.jpg").is_file()
    assert not (tmp_path / "a.txt").exists()


def test_apply_compress_creates_zip_and_leaves_originals(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    dest = str(tmp_path / "out" / "archive.zip")
    manifest = plan(str(tmp_path), "compress", compress_dest=dest)
    result = apply(manifest, str(tmp_path / "trash"))

    assert result["applied_count"] == 1
    assert pathlib.Path(dest).is_file()
    assert (tmp_path / "a.txt").is_file()  # originals untouched
    with zipfile.ZipFile(dest) as zf:
        assert set(zf.namelist()) == {"a.txt", "b.txt"}


def test_apply_delete_moves_to_trash_never_deletes(tmp_path):
    _make_files(tmp_path, {"a.txt": "secret"})
    original_hash = _sha256(tmp_path / "a.txt")
    manifest = plan(str(tmp_path), "delete")
    trash_dir = tmp_path / "trash"
    result = apply(manifest, str(trash_dir))

    assert result["applied_count"] == 1
    assert not (tmp_path / "a.txt").exists()
    trashed = list(trash_dir.rglob("a.txt"))
    assert len(trashed) == 1
    assert _sha256(trashed[0]) == original_hash


def test_apply_isolates_per_item_failure_without_aborting_batch(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    # Simulate a Windows-style lock/failure on one op by deleting its source out-of-band
    # before apply() runs, forcing shutil.move to raise for that item only.
    (tmp_path / "a.txt").unlink()

    result = apply(manifest, str(tmp_path / "trash"))
    statuses = {op["status"] for op in result["ops"]}
    assert "failed" in statuses
    assert "done" in statuses
    assert result["failed_count"] == 1
    assert result["applied_count"] == 1
    assert (tmp_path / "txt" / "b.txt").is_file()


def test_apply_rejects_manifest_not_in_planned_state(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    apply(manifest, str(tmp_path / "trash"))
    with pytest.raises(FsOpsError):
        apply(manifest, str(tmp_path / "trash"))


def test_apply_enforces_max_ops_without_confirmation(tmp_path):
    _make_files(tmp_path, {f"f{i}.txt": str(i) for i in range(5)})
    manifest = plan(str(tmp_path), "organize_by_extension")
    with pytest.raises(FsOpsError):
        apply(manifest, str(tmp_path / "trash"), max_ops=2)

    result = apply(manifest, str(tmp_path / "trash"), max_ops=2, confirm_large_batch=True)
    assert result["applied_count"] == 5


def test_apply_blocks_writes_to_sensitive_dest(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    manifest = plan(str(tmp_path), "compress", compress_dest=str(tmp_path / "archive.zip"))
    manifest["ops"][0]["dst"] = "C:/Windows/evil.zip"  # tamper post-plan to simulate bypass attempt
    result = apply(manifest, str(tmp_path / "trash"), blocked_prefixes=["c:/windows"])
    assert result["ops"][0]["status"] == "failed"
    assert "blocked" in result["ops"][0]["error"].lower()


def test_apply_detects_file_changed_after_plan(tmp_path):
    # WP-33 item 3: a file edited between plan() and apply() must not be moved/deleted --
    # its before_sha256 no longer matches, so the op is marked failed and left untouched.
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    (tmp_path / "a.txt").write_text("changed after plan", encoding="utf-8")

    result = apply(manifest, str(tmp_path / "trash"))

    a_op = next(op for op in result["ops"] if op["src"].endswith("a.txt"))
    b_op = next(op for op in result["ops"] if op["src"].endswith("b.txt"))
    assert a_op["status"] == "failed"
    assert "stale" in a_op["error"].lower()
    assert (tmp_path / "a.txt").is_file()  # untouched, still holds the post-plan edit
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "changed after plan"
    assert b_op["status"] == "done"
    assert (tmp_path / "txt" / "b.txt").is_file()
    assert result["failed_count"] == 1
    assert result["applied_count"] == 1


def test_undo_still_works_for_done_ops_after_a_stale_op_is_skipped(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    (tmp_path / "a.txt").write_text("changed after plan", encoding="utf-8")

    manifest = apply(manifest, str(tmp_path / "trash"))
    manifest = undo(manifest)

    assert (tmp_path / "b.txt").is_file()  # the done op was undone
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "changed after plan"  # left alone


# ── undo ──────────────────────────────────────────────────────────────────────

def test_undo_organize_restores_identical_state_verified_by_hash(tmp_path):
    _make_files(tmp_path, {f"file_{i}.txt": f"content-{i}" for i in range(20)})
    _make_files(tmp_path, {f"image_{i}.jpg": f"binary-{i}" for i in range(5)})
    original_hashes = {p.name: _sha256(p) for p in tmp_path.iterdir() if p.is_file()}

    manifest = plan(str(tmp_path), "organize_by_extension")
    manifest = apply(manifest, str(tmp_path / "trash"))
    assert manifest["applied_count"] == 25

    manifest = undo(manifest)
    assert manifest["status"] == "undone"
    assert manifest["undone_count"] == 25
    assert all(op.get("restore_verified", True) for op in manifest["ops"])

    restored_hashes = {p.name: _sha256(p) for p in tmp_path.iterdir() if p.is_file()}
    assert restored_hashes == original_hashes
    assert not (tmp_path / "txt").exists()
    assert not (tmp_path / "jpg").exists()


def test_undo_delete_restores_from_trash(tmp_path):
    _make_files(tmp_path, {"a.txt": "secret"})
    original_hash = _sha256(tmp_path / "a.txt")
    manifest = plan(str(tmp_path), "delete")
    manifest = apply(manifest, str(tmp_path / "trash"))
    manifest = undo(manifest)

    assert (tmp_path / "a.txt").is_file()
    assert _sha256(tmp_path / "a.txt") == original_hash
    assert manifest["ops"][0]["restore_verified"] is True


def test_undo_compress_just_removes_the_archive(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    dest = str(tmp_path / "archive.zip")
    manifest = plan(str(tmp_path), "compress", compress_dest=dest)
    manifest = apply(manifest, str(tmp_path / "trash"))
    assert pathlib.Path(dest).is_file()

    manifest = undo(manifest)
    assert not pathlib.Path(dest).exists()
    assert (tmp_path / "a.txt").is_file()  # never touched


def test_undo_requires_applied_manifest(tmp_path):
    _make_files(tmp_path, {"a.txt": "1"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    with pytest.raises(FsOpsError):
        undo(manifest)


def test_undo_skips_failed_ops(tmp_path):
    _make_files(tmp_path, {"a.txt": "1", "b.txt": "2"})
    manifest = plan(str(tmp_path), "organize_by_extension")
    (tmp_path / "a.txt").unlink()  # force a.txt's move to fail
    manifest = apply(manifest, str(tmp_path / "trash"))
    assert manifest["failed_count"] == 1

    manifest = undo(manifest)
    assert manifest["undone_count"] == 1
    assert manifest["undo_failed_count"] == 0
