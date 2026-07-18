"""Tests for WP-26: scripts/sciclaw_core/calcdb.py (calculation database with states)."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sciclaw_core.calcdb import CalcDB, CalcDBError, VALID_STATES  # type: ignore  # noqa: E402
from sciclaw_core.provenance import ProvenanceStore  # type: ignore  # noqa: E402


@pytest.fixture
def db(tmp_path):
    return CalcDB(tmp_path / "calculations.db")


@pytest.fixture
def generator_script(tmp_path):
    script = tmp_path / "generate.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    return script


SYSTEM = {
    "molecula": "PFOA", "protonacao": "deprotonated", "material": "Ti3C2Tx",
    "terminacao": "O", "sitio": "top", "orientacao": "vertical", "carga": 0, "celula": "3x3",
}
METHOD = {"codigo": "QE", "funcional": "PBE", "cutoffs": "60/480", "kmesh": "4x4x1", "dispersao": "D3"}


# ── add / get / list ─────────────────────────────────────────────────────────

def test_add_creates_record_in_planejado_by_default(db):
    rec = db.add("PFOA-Ti3C2Tx-O-top", SYSTEM, METHOD)
    assert rec.state == "planejado"
    assert rec.id.startswith("calc_")
    assert rec.system == SYSTEM
    assert rec.method == METHOD
    assert rec.converged is None
    assert rec.used_in_dissertation is False

    fetched = db.get(rec.id)
    assert fetched.to_dict() == rec.to_dict()


def test_add_requires_label(db):
    with pytest.raises(CalcDBError):
        db.add("", SYSTEM, METHOD)


def test_add_rejects_invalid_state(db):
    with pytest.raises(CalcDBError):
        db.add("x", SYSTEM, METHOD, state="not_a_state")


def test_get_unknown_id_returns_none(db):
    assert db.get("calc_nope") is None


def test_list_filters_by_state(db):
    a = db.add("a", SYSTEM, METHOD)
    db.add("b", SYSTEM, METHOD)
    db.transition(a.id, "preparado")

    all_records = db.list()
    assert len(all_records) == 2

    prepared = db.list(state="preparado")
    assert [r.id for r in prepared] == [a.id]


# ── transitions: happy path ──────────────────────────────────────────────────

def test_full_lifecycle_planejado_to_citado(db):
    rec = db.add("full", SYSTEM, METHOD)

    rec = db.transition(rec.id, "preparado")
    assert rec.state == "preparado"

    rec = db.transition(rec.id, "submetido", cluster_job_id="job-123")
    assert rec.state == "submetido"
    assert rec.cluster_job_id == "job-123"

    rec = db.transition(rec.id, "rodando")
    assert rec.state == "rodando"

    rec = db.transition(rec.id, "convergiu", energy_ev=-1234.5, converged=True)
    assert rec.state == "convergiu"
    assert rec.energy_ev == pytest.approx(-1234.5)
    assert rec.converged is True

    rec = db.transition(rec.id, "analisado", prov_output_id="prov_out_1", analysis_ids=["prov_abc"])
    # converged=True was already set in the previous step, so no justification is required here.
    assert rec.state == "analisado"
    assert rec.prov_analysis_ids == ["prov_abc"]

    rec = db.transition(rec.id, "citado")
    assert rec.state == "citado"
    assert rec.updated_at >= rec.created_at


def test_falhou_to_analisado_requires_justification_or_converged_output(db):
    rec = db.add("failing", SYSTEM, METHOD)
    for state in ("preparado", "submetido", "rodando", "falhou"):
        rec = db.transition(rec.id, state)
    assert rec.state == "falhou"

    with pytest.raises(CalcDBError):
        db.transition(rec.id, "analisado")

    rec = db.transition(rec.id, "analisado", justification="SCF diverged after 200 steps; partial DOS still usable")
    assert rec.state == "analisado"
    assert "SCF diverged" in rec.notes


def test_convergiu_to_analisado_without_converged_flag_requires_justification(db):
    rec = db.add("edge", SYSTEM, METHOD)
    for state in ("preparado", "submetido", "rodando", "convergiu"):
        rec = db.transition(rec.id, state)
    # converged was never explicitly recorded as True, so "analisado" needs a justification.
    with pytest.raises(CalcDBError):
        db.transition(rec.id, "analisado")

    rec = db.transition(rec.id, "analisado", converged=True, prov_output_id="prov_xyz_but_unchecked")
    assert rec.state == "analisado"


# ── transitions: rejected ────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_target", ["submetido", "rodando", "convergiu", "analisado", "citado"])
def test_invalid_transition_from_planejado_is_rejected(db, bad_target):
    rec = db.add("bad", SYSTEM, METHOD)
    with pytest.raises(CalcDBError):
        db.transition(rec.id, bad_target)


def test_citado_is_terminal(db):
    rec = db.add("term", SYSTEM, METHOD)
    for state in ("preparado", "submetido", "rodando", "convergiu"):
        rec = db.transition(rec.id, state)
    rec = db.transition(rec.id, "analisado", converged=True, prov_output_id="ignored")
    rec = db.transition(rec.id, "citado")

    for target in VALID_STATES:
        with pytest.raises(CalcDBError):
            db.transition(rec.id, target)


def test_transition_unknown_id_raises(db):
    with pytest.raises(CalcDBError):
        db.transition("calc_nope", "preparado")


def test_transition_unknown_target_state_raises(db):
    rec = db.add("x", SYSTEM, METHOD)
    with pytest.raises(CalcDBError):
        db.transition(rec.id, "not_a_state")


def test_analysis_ids_merge_without_duplicates(db):
    rec = db.add("merge", SYSTEM, METHOD)
    for state in ("preparado", "submetido", "rodando", "convergiu"):
        rec = db.transition(rec.id, state)
    rec = db.transition(rec.id, "analisado", converged=True, prov_output_id="prov_out_1", analysis_ids=["prov_a", "prov_b"])
    assert rec.prov_analysis_ids == ["prov_a", "prov_b"]


# ── update (non-transition field edits) ──────────────────────────────────────

def test_update_edits_fields_without_touching_state(db):
    rec = db.add("upd", SYSTEM, METHOD)
    updated = db.update(rec.id, notes="reviewed", used_in_dissertation=True, cluster_job_id="job-9")
    assert updated.state == "planejado"
    assert updated.notes == "reviewed"
    assert updated.used_in_dissertation is True
    assert updated.cluster_job_id == "job-9"


def test_update_unknown_id_raises(db):
    with pytest.raises(CalcDBError):
        db.update("calc_nope", notes="x")


# ── board ─────────────────────────────────────────────────────────────────────

def test_board_counts_by_state(db):
    a = db.add("a", SYSTEM, METHOD)
    db.add("b", SYSTEM, METHOD)
    db.transition(a.id, "preparado")

    board = db.board()
    assert board["planejado"] == 1
    assert board["preparado"] == 1
    assert board["submetido"] == 0
    assert sum(board.values()) == 2
    assert set(board.keys()) == VALID_STATES


# ── export ────────────────────────────────────────────────────────────────────

def test_export_json_roundtrips(db):
    db.add("a", SYSTEM, METHOD)
    payload = json.loads(db.export(fmt="json"))
    assert len(payload) == 1
    assert payload[0]["system"]["molecula"] == "PFOA"


def test_export_csv_has_flat_columns_one_row_per_calc(db):
    db.add("a", SYSTEM, METHOD)
    db.add("b", SYSTEM, METHOD)
    out = db.export(fmt="csv")
    lines = out.strip().splitlines()
    assert len(lines) == 3  # header + 2 rows
    header = lines[0]
    assert "system_molecula" in header
    assert "method_funcional" in header
    assert "system_json" not in header


def test_export_unknown_format_raises(db):
    with pytest.raises(CalcDBError):
        db.export(fmt="parquet")


def test_export_filters_by_state(db):
    a = db.add("a", SYSTEM, METHOD)
    db.add("b", SYSTEM, METHOD)
    db.transition(a.id, "preparado")
    payload = json.loads(db.export(fmt="json", state="preparado"))
    assert len(payload) == 1
    assert payload[0]["id"] == a.id


# ── provenance linkage (optional prov_store validation) ──────────────────────

def test_prov_store_validates_input_id_on_add(tmp_path, generator_script):
    prov = ProvenanceStore(tmp_path / "prov.db")
    linked_db = CalcDB(tmp_path / "calc.db", prov_store=prov)

    with pytest.raises(CalcDBError):
        linked_db.add("x", SYSTEM, METHOD, prov_input_id="prov_nope")

    real_rec = prov.record(kind="structure", generator_script=str(generator_script))
    calc = linked_db.add("x", SYSTEM, METHOD, prov_input_id=real_rec.id)
    assert calc.prov_input_id == real_rec.id


def test_prov_store_validates_output_and_analysis_ids_on_transition(tmp_path, generator_script):
    prov = ProvenanceStore(tmp_path / "prov.db")
    linked_db = CalcDB(tmp_path / "calc.db", prov_store=prov)
    rec = linked_db.add("x", SYSTEM, METHOD)
    for state in ("preparado", "submetido", "rodando"):
        rec = linked_db.transition(rec.id, state)

    rec = linked_db.transition(rec.id, "convergiu", converged=True)
    with pytest.raises(CalcDBError):
        linked_db.transition(rec.id, "analisado", converged=True, prov_output_id="prov_nope")

    real_rec = prov.record(kind="analysis", generator_script=str(generator_script))
    rec = linked_db.transition(rec.id, "analisado", converged=True, prov_output_id=real_rec.id)
    assert rec.prov_output_id == real_rec.id


def test_no_prov_store_skips_id_validation(db):
    rec = db.add("x", SYSTEM, METHOD, prov_input_id="prov_whatever_unchecked")
    assert rec.prov_input_id == "prov_whatever_unchecked"
