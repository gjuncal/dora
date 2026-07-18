"""
WP-24: mandatory scientific provenance -- an immutable record of how every scientific
artifact (structure, DFT input, calculation, analysis, figure) was produced. This is meant to
be the first scientific work package: WP-23/25/26/27 call ProvenanceStore.record() internally
so provenance capture never depends on manual discipline.

Git is intentionally optional (see docs/PLANO_IMPLEMENTACAO_MELHORIAS_PERFORMANCE_MESTRADO.md
section 0.2): this repo is not required to be a git repository. Traceability comes from
`generator_sha256` (hash of the exact script that produced the artifact) and `project_version`
(a caller-supplied config/version string), not from git. `git_hash_optional` is best-effort and
purely informational when a repo happens to exist.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

ProvKind = Literal["structure", "input", "calculation", "analysis", "figure"]
VALID_KINDS = {"structure", "input", "calculation", "analysis", "figure"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS prov_records (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  project_version TEXT NOT NULL,
  git_hash_optional TEXT NOT NULL,
  software TEXT NOT NULL,
  software_version TEXT NOT NULL,
  hardware_json TEXT NOT NULL,
  params_json TEXT NOT NULL,
  input_path TEXT NOT NULL,
  input_sha256 TEXT NOT NULL,
  output_path TEXT NOT NULL,
  output_sha256 TEXT NOT NULL,
  status TEXT NOT NULL,
  wall_time_s REAL,
  seed INTEGER,
  generator_script TEXT NOT NULL,
  generator_sha256 TEXT NOT NULL,
  parent_ids_json TEXT NOT NULL,
  excluded_reason TEXT NOT NULL,
  notes TEXT NOT NULL
);
"""


class ProvenanceError(ValueError):
    """Raised for invalid record() input or an unknown record id -- never for filesystem/DB
    plumbing failures, which propagate as their natural exception type."""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_hash_optional(cwd: str) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=cwd, capture_output=True, text=True, timeout=5, check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except OSError:
        pass
    return ""


@dataclass
class ProvRecord:
    kind: ProvKind
    generator_script: str
    software: str = ""
    software_version: str = ""
    project_version: str = ""
    hardware: dict[str, Any] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    input_path: str = ""
    output_path: str = ""
    status: str = ""
    wall_time_s: float | None = None
    seed: int | None = None
    parent_ids: list[str] = field(default_factory=list)
    excluded_reason: str = ""
    notes: str = ""
    id: str = field(default_factory=lambda: "prov_" + uuid.uuid4().hex[:12])
    created_at: int = field(default_factory=_now_ms)
    git_hash_optional: str = ""
    generator_sha256: str = ""
    input_sha256: str = ""
    output_sha256: str = ""

    def to_row(self) -> tuple:
        return (
            self.id, self.kind, self.created_at, self.project_version, self.git_hash_optional,
            self.software, self.software_version, json.dumps(self.hardware, ensure_ascii=False),
            json.dumps(self.params, ensure_ascii=False), self.input_path, self.input_sha256,
            self.output_path, self.output_sha256, self.status, self.wall_time_s, self.seed,
            self.generator_script, self.generator_sha256,
            json.dumps(self.parent_ids, ensure_ascii=False), self.excluded_reason, self.notes,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "created_at": self.created_at,
            "project_version": self.project_version,
            "git_hash_optional": self.git_hash_optional,
            "software": self.software,
            "software_version": self.software_version,
            "hardware": self.hardware,
            "params": self.params,
            "input_path": self.input_path,
            "input_sha256": self.input_sha256,
            "output_path": self.output_path,
            "output_sha256": self.output_sha256,
            "status": self.status,
            "wall_time_s": self.wall_time_s,
            "seed": self.seed,
            "generator_script": self.generator_script,
            "generator_sha256": self.generator_sha256,
            "parent_ids": self.parent_ids,
            "excluded_reason": self.excluded_reason,
            "notes": self.notes,
        }

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "ProvRecord":
        return cls(
            id=row["id"],
            kind=row["kind"],
            created_at=row["created_at"],
            project_version=row["project_version"],
            git_hash_optional=row["git_hash_optional"],
            software=row["software"],
            software_version=row["software_version"],
            hardware=json.loads(row["hardware_json"]),
            params=json.loads(row["params_json"]),
            input_path=row["input_path"],
            input_sha256=row["input_sha256"],
            output_path=row["output_path"],
            output_sha256=row["output_sha256"],
            status=row["status"],
            wall_time_s=row["wall_time_s"],
            seed=row["seed"],
            generator_script=row["generator_script"],
            generator_sha256=row["generator_sha256"],
            parent_ids=json.loads(row["parent_ids_json"]),
            excluded_reason=row["excluded_reason"],
            notes=row["notes"],
        )


class ProvenanceStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def _existing_ids(self, ids: list[str]) -> set[str]:
        if not ids:
            return set()
        placeholders = ",".join("?" for _ in ids)
        with self._connect() as con:
            rows = con.execute(
                f"SELECT id FROM prov_records WHERE id IN ({placeholders})", ids
            ).fetchall()
        return {row["id"] for row in rows}

    def record(
        self,
        kind: str,
        generator_script: str,
        *,
        software: str = "",
        software_version: str = "",
        project_version: str = "",
        hardware: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        input_path: str = "",
        output_path: str = "",
        status: str = "",
        wall_time_s: float | None = None,
        seed: int | None = None,
        parent_ids: list[str] | None = None,
        excluded_reason: str = "",
        notes: str = "",
        repo_root: str | None = None,
    ) -> ProvRecord:
        if kind not in VALID_KINDS:
            raise ProvenanceError(f"Invalid kind: {kind!r} (must be one of {sorted(VALID_KINDS)})")
        if not generator_script or not Path(generator_script).is_file():
            raise ProvenanceError(f"generator_script not found: {generator_script!r}")
        if input_path and not Path(input_path).is_file():
            raise ProvenanceError(f"input_path not found: {input_path!r}")
        if output_path and not Path(output_path).is_file():
            raise ProvenanceError(f"output_path not found: {output_path!r}")

        parent_ids = list(parent_ids or [])
        missing_parents = [pid for pid in parent_ids if pid not in self._existing_ids(parent_ids)]
        if missing_parents:
            raise ProvenanceError(f"Unknown parent_ids: {missing_parents}")

        rec = ProvRecord(
            kind=kind,  # type: ignore[arg-type]
            generator_script=generator_script,
            software=software,
            software_version=software_version,
            project_version=project_version,
            hardware=hardware or {},
            params=params or {},
            input_path=input_path,
            output_path=output_path,
            status=status,
            wall_time_s=wall_time_s,
            seed=seed,
            parent_ids=parent_ids,
            excluded_reason=excluded_reason,
            notes=notes,
        )
        rec.generator_sha256 = _sha256_file(generator_script)
        rec.input_sha256 = _sha256_file(input_path) if input_path else ""
        rec.output_sha256 = _sha256_file(output_path) if output_path else ""
        rec.git_hash_optional = _git_hash_optional(repo_root or str(Path(generator_script).resolve().parent))

        with self._connect() as con:
            con.execute(
                """
                INSERT INTO prov_records (
                    id, kind, created_at, project_version, git_hash_optional, software,
                    software_version, hardware_json, params_json, input_path, input_sha256,
                    output_path, output_sha256, status, wall_time_s, seed, generator_script,
                    generator_sha256, parent_ids_json, excluded_reason, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rec.to_row(),
            )
        return rec

    def get(self, record_id: str) -> ProvRecord | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM prov_records WHERE id = ?", (record_id,)).fetchone()
        return ProvRecord.from_row(row) if row else None

    def list_records(self, kind: str | None = None, limit: int = 100) -> list[ProvRecord]:
        query = "SELECT * FROM prov_records"
        params: list[Any] = []
        if kind:
            query += " WHERE kind = ?"
            params.append(kind)
        query += " ORDER BY created_at ASC LIMIT ?"
        params.append(limit)
        with self._connect() as con:
            rows = con.execute(query, params).fetchall()
        return [ProvRecord.from_row(row) for row in rows]

    def verify(self, record_id: str) -> dict[str, Any]:
        """Re-hash generator_script/input/output against what was stored at record() time and
        report drift. Never mutates the record -- provenance is meant to be immutable; a
        drifted file is a finding to investigate, not something to silently update.
        """
        rec = self.get(record_id)
        if rec is None:
            raise ProvenanceError(f"Record not found: {record_id}")

        report: dict[str, Any] = {"id": record_id, "ok": True}
        for label, path, stored_hash in (
            ("generator_script", rec.generator_script, rec.generator_sha256),
            ("input", rec.input_path, rec.input_sha256),
            ("output", rec.output_path, rec.output_sha256),
        ):
            if not path:
                report[label] = {"checked": False}
                continue
            if not Path(path).is_file():
                report[label] = {"checked": True, "missing": True, "drift": True}
                report["ok"] = False
                continue
            current_hash = _sha256_file(path)
            drift = current_hash != stored_hash
            report[label] = {
                "checked": True,
                "missing": False,
                "drift": drift,
                "stored_sha256": stored_hash,
                "current_sha256": current_hash,
            }
            if drift:
                report["ok"] = False

        return report

    def chain(self, record_id: str) -> list[ProvRecord]:
        """Walk parent_ids upward from `record_id` and return the ancestry, deepest ancestor
        first, ending with `record_id` itself -- e.g. structure -> input -> calculation ->
        analysis -> figure.
        """
        rec = self.get(record_id)
        if rec is None:
            raise ProvenanceError(f"Record not found: {record_id}")

        ordered: list[ProvRecord] = []
        seen: set[str] = set()

        def visit(node: ProvRecord) -> None:
            if node.id in seen:
                return
            seen.add(node.id)
            for parent_id in node.parent_ids:
                parent = self.get(parent_id)
                if parent is not None:
                    visit(parent)
            ordered.append(node)

        visit(rec)
        return ordered

    def export(self, fmt: str = "json", kind: str | None = None) -> str:
        records = self.list_records(kind=kind, limit=1_000_000)
        if fmt == "json":
            return json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=2)
        if fmt == "csv":
            if not records:
                return ""
            buf = io.StringIO()
            fieldnames = list(records[0].to_dict().keys())
            writer = csv.DictWriter(buf, fieldnames=fieldnames)
            writer.writeheader()
            for rec in records:
                row = rec.to_dict()
                row["hardware"] = json.dumps(row["hardware"], ensure_ascii=False)
                row["params"] = json.dumps(row["params"], ensure_ascii=False)
                row["parent_ids"] = json.dumps(row["parent_ids"], ensure_ascii=False)
                writer.writerow(row)
            return buf.getvalue()
        raise ProvenanceError(f"Unknown export format: {fmt!r} (must be 'json' or 'csv')")
