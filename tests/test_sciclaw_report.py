"""Tests for WP-27: scripts/sciclaw_core/report.py (traceable reports/figures from calcdb)."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sciclaw_core.calcdb import CalcDB  # type: ignore  # noqa: E402
from sciclaw_core.provenance import ProvenanceStore  # type: ignore  # noqa: E402
from sciclaw_core.report import (  # type: ignore  # noqa: E402
    ReportError,
    generate_adsorption_table,
    generate_convergence_figure,
    generate_progress_report,
)

SYSTEM = {"molecula": "PFOA", "material": "Ti3C2Tx", "terminacao": "O", "sitio": "top", "orientacao": "vertical", "carga": "0"}


@pytest.fixture
def generator_script(tmp_path):
    script = tmp_path / "generate.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    return script


@pytest.fixture
def prov(tmp_path):
    return ProvenanceStore(tmp_path / "prov.db")


@pytest.fixture
def calc_db(tmp_path, prov):
    return CalcDB(tmp_path / "calc.db", prov_store=prov)


def _advance_to(calc_db, calc_id, states, **last_kwargs):
    for state in states[:-1]:
        calc_db.transition(calc_id, state)
    return calc_db.transition(calc_id, states[-1], **last_kwargs)


def _make_analysed_converged_calc(calc_db, prov, generator_script, label, method, energy_ev):
    rec = calc_db.add(label, dict(SYSTEM), method)
    out_prov = prov.record(kind="analysis", generator_script=str(generator_script), output_path=str(generator_script))
    _advance_to(calc_db, rec.id, ["preparado", "submetido", "rodando"])
    calc_db.transition(rec.id, "convergiu", converged=True, energy_ev=energy_ev)
    return calc_db.transition(rec.id, "analisado", prov_output_id=out_prov.id)


# ── adsorption_table ─────────────────────────────────────────────────────────

def test_adsorption_table_only_includes_analisado_and_converged(calc_db, prov, generator_script):
    good = _make_analysed_converged_calc(calc_db, prov, generator_script, "good", {"cutoffs": "60/480"}, -100.0)

    # planejado: never touched -- excluded.
    calc_db.add("untouched", dict(SYSTEM), {})

    # rodando: mid-flight -- excluded.
    running = calc_db.add("running", dict(SYSTEM), {})
    _advance_to(calc_db, running.id, ["preparado", "submetido", "rodando"])

    # falhou -> analisado via justification, but converged is still None -- excluded.
    failed = calc_db.add("failed", dict(SYSTEM), {})
    _advance_to(calc_db, failed.id, ["preparado", "submetido", "rodando", "falhou"])
    calc_db.transition(failed.id, "analisado", justification="partial DOS still useful")

    result = generate_adsorption_table(calc_db, prov_store=prov)
    assert [r["id"] for r in result["rows"]] == [good.id]
    assert result["excluded_count"] == 3
    assert "60/480" not in result["markdown"]  # sanity: table doesn't leak unrelated fields
    assert good.id in result["markdown"]
    assert "Convencao de sinal" in result["markdown"]


def test_adsorption_table_row_includes_output_sha256_from_provenance(calc_db, prov, generator_script):
    rec = _make_analysed_converged_calc(calc_db, prov, generator_script, "x", {}, -50.0)
    result = generate_adsorption_table(calc_db, prov_store=prov)
    assert len(result["rows"][0]["output_sha256"]) == 64
    assert result["prov_parent_ids"] == [rec.prov_output_id]


def test_adsorption_table_empty_calcdb_produces_zero_rows(calc_db, prov):
    result = generate_adsorption_table(calc_db, prov_store=prov)
    assert result["rows"] == []
    assert result["excluded_count"] == 0


def test_adsorption_table_works_without_prov_store(calc_db, prov, generator_script):
    _make_analysed_converged_calc(calc_db, prov, generator_script, "x", {}, -50.0)
    result = generate_adsorption_table(calc_db, prov_store=None)
    assert result["rows"][0]["output_sha256"] == ""


# ── convergence figure ───────────────────────────────────────────────────────

def test_convergence_figure_writes_svg_and_metadata(tmp_path, calc_db, prov, generator_script):
    a = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {"cutoffs": "40/320"}, -90.0)
    b = _make_analysed_converged_calc(calc_db, prov, generator_script, "b", {"cutoffs": "60/480"}, -95.0)
    c = _make_analysed_converged_calc(calc_db, prov, generator_script, "c", {"cutoffs": "80/640"}, -95.2)

    out_path = tmp_path / "conv.svg"
    result = generate_convergence_figure(calc_db, [a.id, b.id, c.id], str(out_path), x_field="cutoffs")

    assert out_path.is_file()
    assert "<svg" in out_path.read_text(encoding="utf-8")
    meta = json.loads(pathlib.Path(result["metadata_path"]).read_text(encoding="utf-8"))
    assert meta["backend"] == "svg-fallback"
    assert len(meta["points"]) == 3
    assert {p["x"] for p in meta["points"]} == {40.0, 60.0, 80.0}
    assert set(result["prov_parent_ids"]) == {a.prov_output_id, b.prov_output_id, c.prov_output_id}


def test_convergence_figure_rejects_unconverged_calc(tmp_path, calc_db, prov, generator_script):
    a = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {"cutoffs": "40/320"}, -90.0)
    running = calc_db.add("running", dict(SYSTEM), {"cutoffs": "60/480"})
    _advance_to(calc_db, running.id, ["preparado", "submetido", "rodando"])

    with pytest.raises(ReportError):
        generate_convergence_figure(calc_db, [a.id, running.id], str(tmp_path / "conv.svg"))


def test_convergence_figure_rejects_unknown_id(tmp_path, calc_db, prov, generator_script):
    a = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {"cutoffs": "40/320"}, -90.0)
    with pytest.raises(ReportError):
        generate_convergence_figure(calc_db, [a.id, "calc_nope"], str(tmp_path / "conv.svg"))


def test_convergence_figure_requires_at_least_two_points(tmp_path, calc_db, prov, generator_script):
    a = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {"cutoffs": "40/320"}, -90.0)
    with pytest.raises(ReportError):
        generate_convergence_figure(calc_db, [a.id], str(tmp_path / "conv.svg"))


def test_convergence_figure_requires_numeric_x_field(tmp_path, calc_db, prov, generator_script):
    a = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {}, -90.0)
    b = _make_analysed_converged_calc(calc_db, prov, generator_script, "b", {}, -91.0)
    with pytest.raises(ReportError):
        generate_convergence_figure(calc_db, [a.id, b.id], str(tmp_path / "conv.svg"), x_field="cutoffs")


# ── progress report ──────────────────────────────────────────────────────────

def test_progress_report_board_counts_match_calcdb(calc_db, prov, generator_script):
    _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {}, -1.0)
    calc_db.add("b", dict(SYSTEM), {})
    running = calc_db.add("c", dict(SYSTEM), {})
    _advance_to(calc_db, running.id, ["preparado", "submetido", "rodando"])

    result = generate_progress_report(calc_db)
    assert result["board"]["analisado"] == 1
    assert result["board"]["planejado"] == 1
    assert result["board"]["rodando"] == 1
    assert sum(result["board"].values()) == 3
    assert "# Relatorio de progresso" in result["markdown"]


def test_progress_report_recent_only_lists_analisado_and_citado(calc_db, prov, generator_script):
    analysed = _make_analysed_converged_calc(calc_db, prov, generator_script, "a", {}, -1.0)
    calc_db.add("planned", dict(SYSTEM), {})

    result = generate_progress_report(calc_db)
    assert [r["id"] for r in result["recent"]] == [analysed.id]
    assert result["prov_parent_ids"] == [analysed.prov_output_id]


def test_progress_report_respects_recent_limit(calc_db, prov, generator_script):
    for i in range(5):
        _make_analysed_converged_calc(calc_db, prov, generator_script, f"c{i}", {}, -float(i))

    result = generate_progress_report(calc_db, recent_limit=2)
    assert len(result["recent"]) == 2
