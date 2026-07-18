"""Tests for WP-25: scripts/sciclaw_core/parsers/qe_pw.py and lammps_log.py."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sciclaw_core.parsers.qe_pw import RY_TO_EV, parse_pw_output  # type: ignore  # noqa: E402
from sciclaw_core.parsers.lammps_log import parse_lammps_log  # type: ignore  # noqa: E402

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "qe"


# ── converged ────────────────────────────────────────────────────────────────

def test_converged_run_is_valid_with_correct_energy_and_units():
    result = parse_pw_output(FIXTURES_DIR / "converged.out")

    assert result["convergence_achieved"] is True
    assert result["job_done"] is True
    assert result["energy_valid"] is True
    assert result["termination_reason"] == "job_done"
    assert result["scf_iterations"] == 5

    assert result["total_energy_ry"] == pytest.approx(-234.56125700)
    assert result["total_energy_ev"] == pytest.approx(-234.56125700 * RY_TO_EV)
    assert result["energy_unit_conversion"] == f"1 Ry = {RY_TO_EV} eV"

    assert result["ecutwfc_ry"] == pytest.approx(60.0)
    assert result["ecutrho_ry"] == pytest.approx(480.0)
    assert result["num_k_points"] == 8
    assert result["max_force_ry_per_au"] == pytest.approx((0.00098765**2 + 0.00087654**2 + 0.00011223**2) ** 0.5)
    assert result["total_force_ry_per_au"] == pytest.approx(0.001580)
    assert result["pressure_kbar"] == pytest.approx(-12.34)
    assert result["wall_time_s"] == pytest.approx(11.42)
    assert result["warnings"] == []


def test_converged_run_includes_raw_path_and_sha256():
    path = FIXTURES_DIR / "converged.out"
    result = parse_pw_output(path)
    assert result["raw_path"] == str(path)
    assert len(result["raw_sha256"]) == 64
    assert result["parser"] == "qe_pw"
    assert result["parser_version"] == "1.0"


# ── not converged ────────────────────────────────────────────────────────────

def test_not_converged_run_is_never_valid():
    result = parse_pw_output(FIXTURES_DIR / "not_converged.out")

    assert result["convergence_achieved"] is False
    assert result["job_done"] is True  # the job itself finished (JOB DONE), scf just didn't converge
    assert result["energy_valid"] is False
    assert result["termination_reason"] == "scf_not_converged"
    assert result["scf_iterations"] == 5  # attempted, from "NOT achieved after 5 iterations"
    # The last total energy line is still extracted for diagnostics, but never marked valid.
    assert result["total_energy_ry"] == pytest.approx(-230.11230000)


def test_not_converged_run_captures_warnings():
    result = parse_pw_output(FIXTURES_DIR / "not_converged.out")
    assert any("IONS ignored" in w for w in result["warnings"])


# ── truncated ────────────────────────────────────────────────────────────────

def test_truncated_run_never_reports_a_valid_energy():
    result = parse_pw_output(FIXTURES_DIR / "truncated.out")

    assert result["job_done"] is False
    assert result["convergence_achieved"] is False
    assert result["energy_valid"] is False
    assert result["termination_reason"] == "truncated"
    assert result["scf_iterations"] is None
    # iteration #5 started (its timing line printed) but never finished with a total-energy line,
    # so the parser correctly still finds one -- from iteration 4 -- while refusing to call it valid.
    assert result["total_energy_ry"] == pytest.approx(-242.05430000)
    assert result["iterations_attempted"] == 5


def test_truncated_run_has_no_forces_or_wall_time():
    result = parse_pw_output(FIXTURES_DIR / "truncated.out")
    assert result["max_force_ry_per_au"] is None
    assert result["total_force_ry_per_au"] is None
    assert result["wall_time_s"] is None
    assert result["pressure_kbar"] is None


# ── generic ──────────────────────────────────────────────────────────────────

def test_parse_pw_output_raises_for_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_pw_output(tmp_path / "does_not_exist.out")


def test_all_three_fixtures_have_distinct_termination_reasons():
    reasons = {
        parse_pw_output(FIXTURES_DIR / name)["termination_reason"]
        for name in ("converged.out", "not_converged.out", "truncated.out")
    }
    assert reasons == {"job_done", "scf_not_converged", "truncated"}


# ── lammps_log (basic) ───────────────────────────────────────────────────────

def test_parse_lammps_log_extracts_thermo_table(tmp_path):
    log = tmp_path / "log.lammps"
    log.write_text(
        "LAMMPS (some version)\n"
        "Step Temp PotEng TotEng Press\n"
        "       0          300      -1234.5      -1230.1          1.5\n"
        "     100        298.5      -1235.1      -1230.4          1.2\n"
        "Loop time of 12.34 on 4 procs for 100 steps\n",
        encoding="utf-8",
    )
    result = parse_lammps_log(log)
    assert result["parser"] == "lammps_log"
    assert result["run_count"] == 1
    run = result["runs"][0]
    assert run["columns"] == ["Step", "Temp", "PotEng", "TotEng", "Press"]
    assert len(run["steps"]) == 2
    assert run["steps"][0]["Temp"] == pytest.approx(300)
    assert run["steps"][1]["TotEng"] == pytest.approx(-1230.4)
    assert run["finished"] is True
    assert result["all_runs_finished"] is True


def test_parse_lammps_log_marks_unfinished_run(tmp_path):
    log = tmp_path / "log.lammps"
    log.write_text(
        "Step Temp PotEng\n"
        "       0          300      -1234.5\n"
        "     100        298.5      -1235.1\n",
        encoding="utf-8",
    )
    result = parse_lammps_log(log)
    assert result["runs"][0]["finished"] is False
    assert result["all_runs_finished"] is False


def test_parse_lammps_log_raises_for_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_lammps_log(tmp_path / "nope.log")
