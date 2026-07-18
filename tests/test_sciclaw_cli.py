"""CLI-level tests for `sciclaw.py prov ...` (WP-24)."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sciclaw  # type: ignore  # noqa: E402


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["sciclaw", *argv])
    code = sciclaw.main(argv)
    return code, capsys.readouterr().out


@pytest.fixture
def generator_script(tmp_path):
    script = tmp_path / "generate.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    return script


def test_record_list_get_verify_chain_export_roundtrip(monkeypatch, capsys, tmp_path, generator_script):
    db = str(tmp_path / "provenance.db")

    code, out = _run(
        monkeypatch, capsys,
        [
            "prov", "record", "--kind", "structure", "--generator-script", str(generator_script),
            "--software", "ASE", "--software-version", "3.22", "--project-version", "v1",
            "--hardware-json", '{"cpu": "Ryzen 7 7700"}', "--params-json", '{"a": 1}',
            "--status", "completed", "--wall-time", "1.5", "--seed", "7",
            "--notes", "pilot", "--db", db,
        ],
    )
    assert code == 0
    record_out = json.loads(out)
    assert record_out["ok"] is True
    structure_id = record_out["record"]["id"]
    assert record_out["record"]["software"] == "ASE"
    assert record_out["record"]["hardware"] == {"cpu": "Ryzen 7 7700"}

    code, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "calculation", "--generator-script", str(generator_script),
         "--parent-id", structure_id, "--db", db],
    )
    assert code == 0
    calc_id = json.loads(out)["record"]["id"]

    code, out = _run(monkeypatch, capsys, ["prov", "list", "--db", db])
    assert code == 0
    listed = json.loads(out)
    assert len(listed["records"]) == 2

    code, out = _run(monkeypatch, capsys, ["prov", "list", "--kind", "calculation", "--db", db])
    assert code == 0
    assert [r["id"] for r in json.loads(out)["records"]] == [calc_id]

    code, out = _run(monkeypatch, capsys, ["prov", "get", structure_id, "--db", db])
    assert code == 0
    assert json.loads(out)["record"]["id"] == structure_id

    code, out = _run(monkeypatch, capsys, ["prov", "verify", calc_id, "--db", db])
    assert code == 0
    assert json.loads(out)["report"]["ok"] is True

    code, out = _run(monkeypatch, capsys, ["prov", "chain", calc_id, "--db", db])
    assert code == 0
    assert [r["id"] for r in json.loads(out)["chain"]] == [structure_id, calc_id]

    code, out = _run(monkeypatch, capsys, ["prov", "export", "--format", "json", "--db", db])
    assert code == 0
    assert len(json.loads(out)) == 2


def test_record_with_invalid_json_errors_cleanly(monkeypatch, capsys, tmp_path, generator_script):
    db = str(tmp_path / "provenance.db")
    code, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "structure", "--generator-script", str(generator_script),
         "--hardware-json", "{not json", "--db", db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_record_with_missing_generator_script_errors_cleanly(monkeypatch, capsys, tmp_path):
    db = str(tmp_path / "provenance.db")
    code, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "structure", "--generator-script", str(tmp_path / "nope.py"), "--db", db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_get_unknown_id_errors_cleanly(monkeypatch, capsys, tmp_path):
    db = str(tmp_path / "provenance.db")
    code, out = _run(monkeypatch, capsys, ["prov", "get", "prov_nope", "--db", db])
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_verify_reports_nonzero_exit_on_drift(monkeypatch, capsys, tmp_path, generator_script):
    db = str(tmp_path / "provenance.db")
    output_file = tmp_path / "out.txt"
    output_file.write_text("original\n", encoding="utf-8")

    _, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "calculation", "--generator-script", str(generator_script),
         "--output", str(output_file), "--db", db],
    )
    rec_id = json.loads(out)["record"]["id"]

    output_file.write_text("tampered\n", encoding="utf-8")
    code, out = _run(monkeypatch, capsys, ["prov", "verify", rec_id, "--db", db])
    assert code == 1
    assert json.loads(out)["report"]["ok"] is False


def test_export_csv_format(monkeypatch, capsys, tmp_path, generator_script):
    db = str(tmp_path / "provenance.db")
    _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "structure", "--generator-script", str(generator_script), "--db", db],
    )
    code, out = _run(monkeypatch, capsys, ["prov", "export", "--format", "csv", "--db", db])
    assert code == 0
    assert "id" in out.splitlines()[0]


def test_no_subcommand_prints_help_and_errors(monkeypatch, capsys):
    code, _ = _run(monkeypatch, capsys, [])
    assert code == 1


# ── WP-25: parse qe-pw / parse lammps-log ───────────────────────────────────

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "qe"


def test_parse_qe_pw_converged(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["parse", "qe-pw", str(FIXTURES_DIR / "converged.out")])
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["result"]["energy_valid"] is True
    assert payload["result"]["termination_reason"] == "job_done"


def test_parse_qe_pw_truncated_never_reports_valid_energy(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["parse", "qe-pw", str(FIXTURES_DIR / "truncated.out")])
    assert code == 0
    payload = json.loads(out)
    assert payload["result"]["energy_valid"] is False
    assert payload["result"]["termination_reason"] == "truncated"


def test_parse_qe_pw_missing_file_errors_cleanly(monkeypatch, capsys, tmp_path):
    code, out = _run(monkeypatch, capsys, ["parse", "qe-pw", str(tmp_path / "nope.out")])
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_parse_qe_pw_with_record_creates_analysis_provenance_linked_to_calculation(
    monkeypatch, capsys, tmp_path, generator_script
):
    db = str(tmp_path / "provenance.db")

    # A minimal calculation record to serve as the analysis's parent.
    _, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "calculation", "--generator-script", str(generator_script),
         "--output", str(FIXTURES_DIR / "converged.out"), "--db", db],
    )
    calc_id = json.loads(out)["record"]["id"]

    code, out = _run(
        monkeypatch, capsys,
        ["parse", "qe-pw", str(FIXTURES_DIR / "converged.out"),
         "--record", "--parent-id", calc_id, "--project-version", "mestrado-v1", "--db", db],
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["provenance_record"]["kind"] == "analysis"
    assert payload["provenance_record"]["parent_ids"] == [calc_id]
    assert payload["provenance_record"]["status"] == "job_done"
    analysis_id = payload["provenance_record"]["id"]

    code, out = _run(monkeypatch, capsys, ["prov", "chain", analysis_id, "--db", db])
    assert code == 0
    assert [r["id"] for r in json.loads(out)["chain"]] == [calc_id, analysis_id]


def test_parse_qe_pw_with_record_and_unknown_parent_errors_cleanly(monkeypatch, capsys, tmp_path):
    db = str(tmp_path / "provenance.db")
    code, out = _run(
        monkeypatch, capsys,
        ["parse", "qe-pw", str(FIXTURES_DIR / "converged.out"), "--record", "--parent-id", "prov_nope", "--db", db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_parse_lammps_log(monkeypatch, capsys, tmp_path):
    log = tmp_path / "log.lammps"
    log.write_text(
        "Step Temp PotEng\n       0  300  -1234.5\n     100  298.5  -1235.1\nLoop time of 1.2\n",
        encoding="utf-8",
    )
    code, out = _run(monkeypatch, capsys, ["parse", "lammps-log", str(log)])
    assert code == 0
    payload = json.loads(out)
    assert payload["result"]["run_count"] == 1
    assert payload["result"]["all_runs_finished"] is True


# ── WP-26: calc add/update/transition/list/board/export/import-csv ─────────

def _calc_dbs(tmp_path):
    return str(tmp_path / "calc.db"), str(tmp_path / "prov.db")


def test_calc_add_and_get_via_list(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    code, out = _run(
        monkeypatch, capsys,
        ["calc", "add", "--label", "PFOA-Ti3C2Tx-O-top", "--molecula", "PFOA",
         "--material", "Ti3C2Tx", "--terminacao", "O", "--codigo", "QE",
         "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["record"]["state"] == "planejado"
    assert payload["record"]["system"]["molecula"] == "PFOA"
    calc_id = payload["record"]["id"]

    code, out = _run(monkeypatch, capsys, ["calc", "list", "--db", db, "--prov-db", prov_db])
    assert code == 0
    assert [r["id"] for r in json.loads(out)["records"]] == [calc_id]


def test_calc_add_requires_label(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    code, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "", "--db", db, "--prov-db", prov_db])
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_calc_transition_lifecycle_and_board(monkeypatch, capsys, tmp_path, generator_script):
    db, prov_db = _calc_dbs(tmp_path)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "x", "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]

    _, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "analysis", "--generator-script", str(generator_script), "--db", prov_db],
    )
    output_prov_id = json.loads(out)["record"]["id"]

    for state in ("preparado", "submetido", "rodando"):
        code, out = _run(
            monkeypatch, capsys,
            ["calc", "transition", calc_id, "--to-state", state, "--db", db, "--prov-db", prov_db],
        )
        assert code == 0

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "convergiu", "--converged",
         "--energy-ev", "-1234.5", "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    assert json.loads(out)["record"]["converged"] is True

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "analisado", "--prov-output-id", output_prov_id,
         "--db", db, "--prov-db", prov_db],
    )
    assert code == 0  # converged=True already recorded, no justification needed

    code, out = _run(monkeypatch, capsys, ["calc", "board", "--db", db, "--prov-db", prov_db])
    assert code == 0
    board = json.loads(out)["board"]
    assert board["analisado"] == 1
    assert sum(board.values()) == 1


def test_calc_transition_invalid_is_rejected(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "x", "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "citado", "--db", db, "--prov-db", prov_db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_calc_transition_to_analisado_without_justification_rejected(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "x", "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]
    for state in ("preparado", "submetido", "rodando", "falhou"):
        _run(monkeypatch, capsys, ["calc", "transition", calc_id, "--to-state", state, "--db", db, "--prov-db", prov_db])

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "analisado", "--db", db, "--prov-db", prov_db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "analisado", "--justification", "run failed but useful",
         "--db", db, "--prov-db", prov_db],
    )
    assert code == 0


def test_calc_update_edits_fields(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "x", "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "update", calc_id, "--notes", "reviewed", "--used-in-dissertation",
         "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    payload = json.loads(out)["record"]
    assert payload["notes"] == "reviewed"
    assert payload["used_in_dissertation"] is True
    assert payload["state"] == "planejado"


def test_calc_update_unknown_id_errors_cleanly(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    code, out = _run(monkeypatch, capsys, ["calc", "update", "calc_nope", "--notes", "x", "--db", db, "--prov-db", prov_db])
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_calc_export_csv_flat_columns(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _run(monkeypatch, capsys, ["calc", "add", "--label", "a", "--molecula", "PFOA", "--db", db, "--prov-db", prov_db])
    _run(monkeypatch, capsys, ["calc", "add", "--label", "b", "--molecula", "PFOS", "--db", db, "--prov-db", prov_db])

    code, out = _run(monkeypatch, capsys, ["calc", "export", "--format", "csv", "--db", db, "--prov-db", prov_db])
    assert code == 0
    lines = out.strip().splitlines()
    assert len(lines) == 3
    assert "system_molecula" in lines[0]


def test_calc_export_json(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _run(monkeypatch, capsys, ["calc", "add", "--label", "a", "--db", db, "--prov-db", prov_db])
    code, out = _run(monkeypatch, capsys, ["calc", "export", "--format", "json", "--db", db, "--prov-db", prov_db])
    assert code == 0
    assert len(json.loads(out)) == 1


def test_calc_import_csv_creates_one_record_per_row(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    csv_path = tmp_path / "matrix.csv"
    csv_path.write_text(
        "label,molecula,material,terminacao,sitio,orientacao,carga,celula,codigo,funcional\n"
        "PFOA-Ti3C2Tx-O-top,PFOA,Ti3C2Tx,O,top,vertical,0,3x3,QE,PBE\n"
        "PFOA-Ti3C2Tx-O-bridge,PFOA,Ti3C2Tx,O,bridge,vertical,0,3x3,QE,PBE\n",
        encoding="utf-8",
    )
    code, out = _run(monkeypatch, capsys, ["calc", "import-csv", str(csv_path), "--db", db, "--prov-db", prov_db])
    assert code == 0
    payload = json.loads(out)
    assert payload["count"] == 2

    code, out = _run(monkeypatch, capsys, ["calc", "list", "--db", db, "--prov-db", prov_db])
    assert len(json.loads(out)["records"]) == 2


def test_calc_import_csv_missing_file_errors_cleanly(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    code, out = _run(monkeypatch, capsys, ["calc", "import-csv", str(tmp_path / "nope.csv"), "--db", db, "--prov-db", prov_db])
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_calc_transition_with_unknown_prov_output_id_rejected(monkeypatch, capsys, tmp_path):
    db, prov_db = _calc_dbs(tmp_path)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "x", "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]
    for state in ("preparado", "submetido", "rodando"):
        _run(monkeypatch, capsys, ["calc", "transition", calc_id, "--to-state", state, "--db", db, "--prov-db", prov_db])

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "convergiu", "--converged",
         "--db", db, "--prov-db", prov_db],
    )
    assert code == 0

    code, out = _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "analisado", "--converged",
         "--prov-output-id", "prov_nope", "--db", db, "--prov-db", prov_db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


# ── WP-27: report generate --kind adsorption_table/convergence/progress ────

def _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, label, cutoffs, energy_ev):
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", label, "--cutoffs", cutoffs, "--db", db, "--prov-db", prov_db])
    calc_id = json.loads(out)["record"]["id"]
    for state in ("preparado", "submetido", "rodando"):
        _run(monkeypatch, capsys, ["calc", "transition", calc_id, "--to-state", state, "--db", db, "--prov-db", prov_db])
    _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "convergiu", "--converged",
         "--energy-ev", str(energy_ev), "--db", db, "--prov-db", prov_db],
    )
    _, out = _run(
        monkeypatch, capsys,
        ["prov", "record", "--kind", "analysis", "--generator-script", str(generator_script),
         "--output", str(generator_script), "--db", prov_db],
    )
    prov_id = json.loads(out)["record"]["id"]
    _run(
        monkeypatch, capsys,
        ["calc", "transition", calc_id, "--to-state", "analisado", "--prov-output-id", prov_id,
         "--db", db, "--prov-db", prov_db],
    )
    return calc_id, prov_id


def test_report_generate_adsorption_table_writes_file_and_records_provenance(
    monkeypatch, capsys, tmp_path, generator_script
):
    db, prov_db = _calc_dbs(tmp_path)
    _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, "a", "60/480", -100.0)

    out_dir = tmp_path / "reports"
    code, out = _run(
        monkeypatch, capsys,
        ["report", "generate", "--kind", "adsorption_table", "--out-dir", str(out_dir),
         "--record", "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True
    assert pathlib.Path(payload["path"]).is_file()
    assert "Convencao de sinal" in pathlib.Path(payload["path"]).read_text(encoding="utf-8")
    assert payload["provenance_record"]["kind"] == "analysis"


def test_report_generate_progress(monkeypatch, capsys, tmp_path, generator_script):
    db, prov_db = _calc_dbs(tmp_path)
    _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, "a", "60/480", -1.0)
    _run(monkeypatch, capsys, ["calc", "add", "--label", "b", "--db", db, "--prov-db", prov_db])

    out_dir = tmp_path / "reports"
    code, out = _run(
        monkeypatch, capsys,
        ["report", "generate", "--kind", "progress", "--out-dir", str(out_dir), "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["result"]["board"]["analisado"] == 1
    assert payload["result"]["board"]["planejado"] == 1


def test_report_generate_convergence_writes_svg(monkeypatch, capsys, tmp_path, generator_script):
    db, prov_db = _calc_dbs(tmp_path)
    a_id, _ = _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, "a", "40/320", -90.0)
    b_id, _ = _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, "b", "60/480", -95.0)

    out_svg = tmp_path / "conv.svg"
    code, out = _run(
        monkeypatch, capsys,
        ["report", "generate", "--kind", "convergence", "--calc-id", a_id, "--calc-id", b_id,
         "--out", str(out_svg), "--x-field", "cutoffs", "--db", db, "--prov-db", prov_db],
    )
    assert code == 0
    assert out_svg.is_file()
    assert "<svg" in out_svg.read_text(encoding="utf-8")


def test_report_generate_convergence_rejects_unconverged_calc(monkeypatch, capsys, tmp_path, generator_script):
    db, prov_db = _calc_dbs(tmp_path)
    a_id, _ = _make_analysed_converged_calc_via_cli(monkeypatch, capsys, db, prov_db, generator_script, "a", "40/320", -90.0)
    _, out = _run(monkeypatch, capsys, ["calc", "add", "--label", "planned", "--cutoffs", "60/480", "--db", db, "--prov-db", prov_db])
    b_id = json.loads(out)["record"]["id"]

    code, out = _run(
        monkeypatch, capsys,
        ["report", "generate", "--kind", "convergence", "--calc-id", a_id, "--calc-id", b_id,
         "--out", str(tmp_path / "conv.svg"), "--db", db, "--prov-db", prov_db],
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_report_generate_unknown_kind_rejected_by_argparse():
    with pytest.raises(SystemExit):
        sciclaw.main(["report", "generate", "--kind", "not_a_kind"])
