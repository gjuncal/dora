"""Tests for WP-24 (mandatory scientific provenance): scripts/sciclaw_core/provenance.py."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sciclaw_core.provenance import ProvenanceError, ProvenanceStore  # type: ignore  # noqa: E402


@pytest.fixture
def store(tmp_path):
    return ProvenanceStore(tmp_path / "provenance.db")


@pytest.fixture
def generator_script(tmp_path):
    script = tmp_path / "generate.py"
    script.write_text("print('hello')\n", encoding="utf-8")
    return script


@pytest.fixture
def input_file(tmp_path):
    path = tmp_path / "input.in"
    path.write_text("&control\n/\n", encoding="utf-8")
    return path


@pytest.fixture
def output_file(tmp_path):
    path = tmp_path / "output.out"
    path.write_text("! total energy = -123.456 Ry\n", encoding="utf-8")
    return path


# ── record() ─────────────────────────────────────────────────────────────────

def test_record_computes_hashes_and_persists_all_fields(store, generator_script, input_file, output_file):
    rec = store.record(
        kind="calculation",
        generator_script=str(generator_script),
        software="Quantum ESPRESSO",
        software_version="7.2",
        project_version="mestrado-v1",
        hardware={"cpu": "Ryzen 7 7700", "gpu": "RTX 5070"},
        params={"ecutwfc": 60, "kpoints": [4, 4, 1]},
        input_path=str(input_file),
        output_path=str(output_file),
        status="completed",
        wall_time_s=123.4,
        seed=42,
        notes="pilot run",
    )

    assert rec.kind == "calculation"
    assert rec.software == "Quantum ESPRESSO"
    assert rec.project_version == "mestrado-v1"
    assert rec.git_hash_optional == ""  # tmp_path is not a git repo
    assert len(rec.generator_sha256) == 64
    assert len(rec.input_sha256) == 64
    assert len(rec.output_sha256) == 64
    assert rec.hardware == {"cpu": "Ryzen 7 7700", "gpu": "RTX 5070"}
    assert rec.params == {"ecutwfc": 60, "kpoints": [4, 4, 1]}

    fetched = store.get(rec.id)
    assert fetched is not None
    assert fetched.to_dict() == rec.to_dict()


def test_record_without_input_or_output_leaves_hashes_empty(store, generator_script):
    rec = store.record(kind="structure", generator_script=str(generator_script))
    assert rec.input_sha256 == ""
    assert rec.output_sha256 == ""


def test_record_rejects_invalid_kind(store, generator_script):
    with pytest.raises(ProvenanceError, match="Invalid kind"):
        store.record(kind="bogus", generator_script=str(generator_script))


def test_record_rejects_missing_generator_script(store, tmp_path):
    with pytest.raises(ProvenanceError, match="generator_script not found"):
        store.record(kind="structure", generator_script=str(tmp_path / "does_not_exist.py"))


def test_record_rejects_missing_input_path(store, generator_script, tmp_path):
    with pytest.raises(ProvenanceError, match="input_path not found"):
        store.record(
            kind="input", generator_script=str(generator_script), input_path=str(tmp_path / "missing.in")
        )


def test_record_rejects_missing_output_path(store, generator_script, tmp_path):
    with pytest.raises(ProvenanceError, match="output_path not found"):
        store.record(
            kind="calculation", generator_script=str(generator_script), output_path=str(tmp_path / "missing.out")
        )


def test_record_rejects_unknown_parent_ids(store, generator_script):
    with pytest.raises(ProvenanceError, match="Unknown parent_ids"):
        store.record(kind="input", generator_script=str(generator_script), parent_ids=["prov_doesnotexist"])


def test_record_accepts_known_parent_ids(store, generator_script):
    parent = store.record(kind="structure", generator_script=str(generator_script))
    child = store.record(kind="input", generator_script=str(generator_script), parent_ids=[parent.id])
    assert child.parent_ids == [parent.id]


# ── get() / list_records() ──────────────────────────────────────────────────

def test_get_returns_none_for_unknown_id(store):
    assert store.get("prov_nope") is None


def test_list_records_filters_by_kind_and_orders_by_created_at(store, generator_script):
    a = store.record(kind="structure", generator_script=str(generator_script))
    b = store.record(kind="calculation", generator_script=str(generator_script))
    c = store.record(kind="calculation", generator_script=str(generator_script))

    all_records = store.list_records()
    assert [r.id for r in all_records] == [a.id, b.id, c.id]

    calcs = store.list_records(kind="calculation")
    assert [r.id for r in calcs] == [b.id, c.id]


# ── verify() ─────────────────────────────────────────────────────────────────

def test_verify_reports_no_drift_when_files_unchanged(store, generator_script, input_file, output_file):
    rec = store.record(
        kind="calculation", generator_script=str(generator_script),
        input_path=str(input_file), output_path=str(output_file),
    )
    report = store.verify(rec.id)
    assert report["ok"] is True
    assert report["generator_script"]["drift"] is False
    assert report["input"]["drift"] is False
    assert report["output"]["drift"] is False


def test_verify_detects_output_drift(store, generator_script, output_file):
    rec = store.record(kind="calculation", generator_script=str(generator_script), output_path=str(output_file))
    output_file.write_text("! total energy = -999.999 Ry (tampered)\n", encoding="utf-8")

    report = store.verify(rec.id)
    assert report["ok"] is False
    assert report["output"]["drift"] is True
    assert report["output"]["stored_sha256"] != report["output"]["current_sha256"]
    assert report["generator_script"]["drift"] is False  # untouched file stays clean


def test_verify_detects_missing_output_file(store, generator_script, output_file):
    rec = store.record(kind="calculation", generator_script=str(generator_script), output_path=str(output_file))
    output_file.unlink()

    report = store.verify(rec.id)
    assert report["ok"] is False
    assert report["output"]["missing"] is True
    assert report["output"]["drift"] is True


def test_verify_skips_unchecked_paths_that_were_never_set(store, generator_script):
    rec = store.record(kind="structure", generator_script=str(generator_script))
    report = store.verify(rec.id)
    assert report["input"] == {"checked": False}
    assert report["output"] == {"checked": False}
    assert report["ok"] is True


def test_verify_raises_for_unknown_record(store):
    with pytest.raises(ProvenanceError, match="Record not found"):
        store.verify("prov_nope")


# ── chain() ──────────────────────────────────────────────────────────────────

def test_chain_walks_structure_to_figure(store, generator_script):
    structure = store.record(kind="structure", generator_script=str(generator_script))
    inp = store.record(kind="input", generator_script=str(generator_script), parent_ids=[structure.id])
    calc = store.record(kind="calculation", generator_script=str(generator_script), parent_ids=[inp.id])
    analysis = store.record(kind="analysis", generator_script=str(generator_script), parent_ids=[calc.id])
    figure = store.record(kind="figure", generator_script=str(generator_script), parent_ids=[analysis.id])

    chain = store.chain(figure.id)
    assert [r.id for r in chain] == [structure.id, inp.id, calc.id, analysis.id, figure.id]


def test_chain_of_a_root_record_is_just_itself(store, generator_script):
    rec = store.record(kind="structure", generator_script=str(generator_script))
    assert [r.id for r in store.chain(rec.id)] == [rec.id]


def test_chain_raises_for_unknown_record(store):
    with pytest.raises(ProvenanceError, match="Record not found"):
        store.chain("prov_nope")


# ── export() ─────────────────────────────────────────────────────────────────

def test_export_json_round_trips_all_records(store, generator_script):
    rec = store.record(kind="calculation", generator_script=str(generator_script), notes="x")
    exported = json.loads(store.export(fmt="json"))
    assert len(exported) == 1
    assert exported[0]["id"] == rec.id
    assert exported[0]["notes"] == "x"


def test_export_csv_has_header_and_one_row_per_record(store, generator_script):
    store.record(kind="structure", generator_script=str(generator_script))
    store.record(kind="calculation", generator_script=str(generator_script))

    csv_text = store.export(fmt="csv")
    lines = csv_text.strip().splitlines()
    assert len(lines) == 3  # header + 2 records
    assert "id" in lines[0]


def test_export_csv_on_empty_store_returns_empty_string(store):
    assert store.export(fmt="csv") == ""


def test_export_rejects_unknown_format(store, generator_script):
    store.record(kind="structure", generator_script=str(generator_script))
    with pytest.raises(ProvenanceError, match="Unknown export format"):
        store.export(fmt="xml")


def test_export_filters_by_kind(store, generator_script):
    store.record(kind="structure", generator_script=str(generator_script))
    calc = store.record(kind="calculation", generator_script=str(generator_script))

    exported = json.loads(store.export(fmt="json", kind="calculation"))
    assert len(exported) == 1
    assert exported[0]["id"] == calc.id
