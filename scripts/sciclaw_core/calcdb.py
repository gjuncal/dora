"""
WP-26: calculation database with formal state -- every masters-thesis calculation tracked from
planning to citation in the dissertation.

Provenance (WP-24, sciclaw_core/provenance.py) and this module have distinct, non-overlapping
roles (see plan risk note): prov_records are immutable evidence of *how* an artifact was
produced; `calculations` rows are the mutable *where-is-it-in-the-workflow* state, linked to
prov_records by id (prov_input_id/prov_output_id/prov_analysis_ids) rather than duplicating their
contents.

States: planejado -> preparado -> submetido -> rodando -> {convergiu, falhou} -> analisado -> citado.
Transitions are validated against ALLOWED_TRANSITIONS; transitioning into "analisado" additionally
requires either a parsed+converged output (prov_output_id set and converged=True) or an explicit
justification (e.g. a failed run still worth a partial/negative-result analysis).
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_STATES = {
    "planejado", "preparado", "submetido", "rodando",
    "convergiu", "falhou", "analisado", "citado",
}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "planejado": {"preparado"},
    "preparado": {"submetido"},
    "submetido": {"rodando"},
    "rodando": {"convergiu", "falhou"},
    "convergiu": {"analisado"},
    "falhou": {"analisado"},
    "analisado": {"citado"},
    "citado": set(),
}

SYSTEM_AXES = ("molecula", "protonacao", "material", "terminacao", "sitio", "orientacao", "carga", "celula")
METHOD_FIELDS = ("codigo", "funcional", "cutoffs", "kmesh", "dispersao")

SCHEMA = """
CREATE TABLE IF NOT EXISTS calculations (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  system_json TEXT NOT NULL,
  method_json TEXT NOT NULL,
  state TEXT NOT NULL,
  prov_input_id TEXT NOT NULL,
  prov_output_id TEXT NOT NULL,
  prov_analysis_ids_json TEXT NOT NULL,
  cluster_job_id TEXT NOT NULL,
  energy_ev REAL,
  converged INTEGER,
  used_in_dissertation INTEGER NOT NULL,
  notes TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
"""


class CalcDBError(ValueError):
    """Raised for invalid input, an unknown record id, or a rejected state transition."""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _bool_or_none(value: int | None) -> bool | None:
    return None if value is None else bool(value)


@dataclass
class CalculationRecord:
    label: str
    system: dict[str, Any] = field(default_factory=dict)
    method: dict[str, Any] = field(default_factory=dict)
    state: str = "planejado"
    prov_input_id: str = ""
    prov_output_id: str = ""
    prov_analysis_ids: list[str] = field(default_factory=list)
    cluster_job_id: str = ""
    energy_ev: float | None = None
    converged: bool | None = None
    used_in_dissertation: bool = False
    notes: str = ""
    id: str = field(default_factory=lambda: "calc_" + uuid.uuid4().hex[:12])
    created_at: int = field(default_factory=_now_ms)
    updated_at: int = field(default_factory=_now_ms)

    def to_row(self) -> tuple:
        return (
            self.id, self.label, json.dumps(self.system, ensure_ascii=False),
            json.dumps(self.method, ensure_ascii=False), self.state,
            self.prov_input_id, self.prov_output_id,
            json.dumps(self.prov_analysis_ids, ensure_ascii=False), self.cluster_job_id,
            self.energy_ev, None if self.converged is None else int(self.converged),
            int(self.used_in_dissertation), self.notes, self.created_at, self.updated_at,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "system": self.system,
            "method": self.method,
            "state": self.state,
            "prov_input_id": self.prov_input_id,
            "prov_output_id": self.prov_output_id,
            "prov_analysis_ids": self.prov_analysis_ids,
            "cluster_job_id": self.cluster_job_id,
            "energy_ev": self.energy_ev,
            "converged": self.converged,
            "used_in_dissertation": self.used_in_dissertation,
            "notes": self.notes,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "CalculationRecord":
        return cls(
            id=row["id"],
            label=row["label"],
            system=json.loads(row["system_json"]),
            method=json.loads(row["method_json"]),
            state=row["state"],
            prov_input_id=row["prov_input_id"],
            prov_output_id=row["prov_output_id"],
            prov_analysis_ids=json.loads(row["prov_analysis_ids_json"]),
            cluster_job_id=row["cluster_job_id"],
            energy_ev=row["energy_ev"],
            converged=_bool_or_none(row["converged"]),
            used_in_dissertation=bool(row["used_in_dissertation"]),
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class CalcDB:
    def __init__(self, path: str | Path, prov_store: Any | None = None) -> None:
        """`prov_store` is an optional sciclaw_core.provenance.ProvenanceStore used to validate
        that prov_input_id/prov_output_id/prov_analysis_ids actually exist. When omitted, ids are
        stored as opaque strings without cross-checking (calcdb never requires provenance to be
        wired up to be usable on its own).
        """
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.prov_store = prov_store
        with self._connect() as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def _check_prov_id(self, prov_id: str) -> None:
        if not prov_id or self.prov_store is None:
            return
        if self.prov_store.get(prov_id) is None:
            raise CalcDBError(f"Unknown provenance id: {prov_id!r}")

    def add(
        self,
        label: str,
        system: dict[str, Any] | None = None,
        method: dict[str, Any] | None = None,
        *,
        state: str = "planejado",
        prov_input_id: str = "",
        cluster_job_id: str = "",
        notes: str = "",
    ) -> CalculationRecord:
        if not label:
            raise CalcDBError("label is required")
        if state not in VALID_STATES:
            raise CalcDBError(f"Invalid state: {state!r} (must be one of {sorted(VALID_STATES)})")
        self._check_prov_id(prov_input_id)

        rec = CalculationRecord(
            label=label,
            system=system or {},
            method=method or {},
            state=state,
            prov_input_id=prov_input_id,
            cluster_job_id=cluster_job_id,
            notes=notes,
        )
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO calculations (
                    id, label, system_json, method_json, state, prov_input_id, prov_output_id,
                    prov_analysis_ids_json, cluster_job_id, energy_ev, converged,
                    used_in_dissertation, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rec.to_row(),
            )
        return rec

    def get(self, calc_id: str) -> CalculationRecord | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM calculations WHERE id = ?", (calc_id,)).fetchone()
        return CalculationRecord.from_row(row) if row else None

    def list(self, state: str | None = None, limit: int = 1000) -> list[CalculationRecord]:
        query = "SELECT * FROM calculations"
        params: list[Any] = []
        if state:
            query += " WHERE state = ?"
            params.append(state)
        query += " ORDER BY created_at ASC LIMIT ?"
        params.append(limit)
        with self._connect() as con:
            rows = con.execute(query, params).fetchall()
        return [CalculationRecord.from_row(row) for row in rows]

    def _save(self, rec: CalculationRecord) -> CalculationRecord:
        rec.updated_at = _now_ms()
        with self._connect() as con:
            con.execute(
                """
                UPDATE calculations SET
                    label = ?, system_json = ?, method_json = ?, state = ?, prov_input_id = ?,
                    prov_output_id = ?, prov_analysis_ids_json = ?, cluster_job_id = ?,
                    energy_ev = ?, converged = ?, used_in_dissertation = ?, notes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    rec.label, json.dumps(rec.system, ensure_ascii=False),
                    json.dumps(rec.method, ensure_ascii=False), rec.state, rec.prov_input_id,
                    rec.prov_output_id, json.dumps(rec.prov_analysis_ids, ensure_ascii=False),
                    rec.cluster_job_id, rec.energy_ev,
                    None if rec.converged is None else int(rec.converged),
                    int(rec.used_in_dissertation), rec.notes, rec.updated_at, rec.id,
                ),
            )
        return rec

    def update(
        self,
        calc_id: str,
        *,
        cluster_job_id: str | None = None,
        prov_input_id: str | None = None,
        used_in_dissertation: bool | None = None,
        notes: str | None = None,
    ) -> CalculationRecord:
        """Direct field edits that do NOT change `state` (no transition validation applies)."""
        rec = self.get(calc_id)
        if rec is None:
            raise CalcDBError(f"Calculation not found: {calc_id}")

        if cluster_job_id is not None:
            rec.cluster_job_id = cluster_job_id
        if prov_input_id is not None:
            self._check_prov_id(prov_input_id)
            rec.prov_input_id = prov_input_id
        if used_in_dissertation is not None:
            rec.used_in_dissertation = used_in_dissertation
        if notes is not None:
            rec.notes = notes

        return self._save(rec)

    def transition(
        self,
        calc_id: str,
        to_state: str,
        *,
        prov_output_id: str | None = None,
        analysis_ids: list[str] | None = None,
        energy_ev: float | None = None,
        converged: bool | None = None,
        cluster_job_id: str | None = None,
        justification: str = "",
    ) -> CalculationRecord:
        rec = self.get(calc_id)
        if rec is None:
            raise CalcDBError(f"Calculation not found: {calc_id}")
        if to_state not in VALID_STATES:
            raise CalcDBError(f"Invalid state: {to_state!r} (must be one of {sorted(VALID_STATES)})")

        allowed = ALLOWED_TRANSITIONS.get(rec.state, set())
        if to_state not in allowed:
            raise CalcDBError(f"Invalid transition: {rec.state!r} -> {to_state!r} (allowed: {sorted(allowed)})")

        if prov_output_id is not None:
            self._check_prov_id(prov_output_id)
        for aid in analysis_ids or []:
            self._check_prov_id(aid)

        effective_output_id = prov_output_id if prov_output_id is not None else rec.prov_output_id
        effective_converged = converged if converged is not None else rec.converged

        if to_state == "analisado":
            has_parsed_converged_output = bool(effective_output_id) and effective_converged is True
            if not has_parsed_converged_output and not justification:
                raise CalcDBError(
                    "Transition to 'analisado' requires a parsed+converged output "
                    "(prov_output_id set and converged=True) or an explicit justification"
                )

        rec.state = to_state
        if prov_output_id is not None:
            rec.prov_output_id = prov_output_id
        if analysis_ids:
            merged = list(rec.prov_analysis_ids)
            for aid in analysis_ids:
                if aid not in merged:
                    merged.append(aid)
            rec.prov_analysis_ids = merged
        if energy_ev is not None:
            rec.energy_ev = energy_ev
        if converged is not None:
            rec.converged = converged
        if cluster_job_id is not None:
            rec.cluster_job_id = cluster_job_id
        if justification:
            rec.notes = f"{rec.notes}\n[{to_state}] {justification}".strip()

        return self._save(rec)

    def board(self) -> dict[str, int]:
        board = {state: 0 for state in VALID_STATES}
        with self._connect() as con:
            rows = con.execute("SELECT state, COUNT(*) AS n FROM calculations GROUP BY state").fetchall()
        for row in rows:
            board[row["state"]] = row["n"]
        return board

    def export(self, fmt: str = "csv", state: str | None = None) -> str:
        records = self.list(state=state, limit=1_000_000)
        if fmt == "json":
            return json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=2)
        if fmt == "csv":
            fieldnames = [
                "id", "label", *[f"system_{axis}" for axis in SYSTEM_AXES],
                *[f"method_{field_name}" for field_name in METHOD_FIELDS],
                "state", "prov_input_id", "prov_output_id", "prov_analysis_ids",
                "cluster_job_id", "energy_ev", "converged", "used_in_dissertation", "notes",
                "created_at", "updated_at",
            ]
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=fieldnames)
            writer.writeheader()
            for rec in records:
                row: dict[str, Any] = {
                    "id": rec.id,
                    "label": rec.label,
                    "state": rec.state,
                    "prov_input_id": rec.prov_input_id,
                    "prov_output_id": rec.prov_output_id,
                    "prov_analysis_ids": json.dumps(rec.prov_analysis_ids, ensure_ascii=False),
                    "cluster_job_id": rec.cluster_job_id,
                    "energy_ev": rec.energy_ev,
                    "converged": rec.converged,
                    "used_in_dissertation": rec.used_in_dissertation,
                    "notes": rec.notes,
                    "created_at": rec.created_at,
                    "updated_at": rec.updated_at,
                }
                for axis in SYSTEM_AXES:
                    row[f"system_{axis}"] = rec.system.get(axis, "")
                for field_name in METHOD_FIELDS:
                    row[f"method_{field_name}"] = rec.method.get(field_name, "")
                writer.writerow(row)
            return buf.getvalue()
        raise CalcDBError(f"Unknown export format: {fmt!r} (must be 'json' or 'csv'; parquet deferred, see WP-24 precedent)")
