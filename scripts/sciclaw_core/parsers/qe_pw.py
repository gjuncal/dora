"""
WP-25: parser for Quantum ESPRESSO pw.x (SCF/relax) text output.

Hard rule from the masters-thesis context: never report an unconverged or truncated run's
energy as valid. `energy_valid` is only True when the run both converged AND reached its
normal "JOB DONE" termination -- a truncated file (killed mid-iteration, no walltime summary,
no JOB DONE) always gets `energy_valid: False` even though a "total energy" line exists in the
file from its last completed iteration.

Parsing is done with stable text anchors rather than a strict grammar, since pw.x output format
drifts slightly across QE versions -- `parser_version` is included in every result so a caller
can tell which parsing rules produced it.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

PARSER_VERSION = "1.0"
RY_TO_EV = 13.605693122994  # CODATA 2018, same constant Quantum ESPRESSO itself uses
ENERGY_UNIT_NOTE = f"1 Ry = {RY_TO_EV} eV"

_TOTAL_ENERGY_RE = re.compile(r"^\s*total energy\s*=\s*(-?[\d.]+)\s*Ry", re.MULTILINE)
_CONVERGED_RE = re.compile(r"convergence has been achieved in\s*(\d+)\s*iterations")
_NOT_CONVERGED_RE = re.compile(r"convergence NOT achieved after\s*(\d+)\s*iterations")
_ITERATION_RE = re.compile(r"^\s*iteration #\s*(\d+)", re.MULTILINE)
_ECUTWFC_RE = re.compile(r"kinetic-energy cutoff\s*=\s*(-?[\d.]+)\s*Ry")
_ECUTRHO_RE = re.compile(r"charge density cutoff\s*=\s*(-?[\d.]+)\s*Ry")
_KPOINTS_RE = re.compile(r"number of k points\s*=\s*(\d+)")
_ATOM_FORCE_RE = re.compile(
    r"^\s*atom\s+\d+\s+type\s+\d+\s+force\s*=\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", re.MULTILINE
)
_TOTAL_FORCE_RE = re.compile(r"Total force\s*=\s*(-?[\d.]+)")
_STRESS_PRESSURE_RE = re.compile(r"stress\s*\(Ry/bohr\*\*3\)\s*\(kbar\)\s*P=\s*(-?[\d.]+)")
_WALL_TIME_RE = re.compile(r"PWSCF\s*:\s*-?[\d.]+s CPU\s*(-?[\d.]+)s WALL")
_JOB_DONE_RE = re.compile(r"JOB DONE")
_WARNING_RE = re.compile(r"^\s*Warning:.*$", re.MULTILINE)


def _sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _max_force_magnitude(text: str) -> float | None:
    magnitudes = [
        (float(fx) ** 2 + float(fy) ** 2 + float(fz) ** 2) ** 0.5
        for fx, fy, fz in _ATOM_FORCE_RE.findall(text)
    ]
    return max(magnitudes) if magnitudes else None


def parse_pw_output(path: str | Path) -> dict[str, Any]:
    """Parse a pw.x output file. Raises FileNotFoundError if `path` does not exist -- callers
    should not swallow that, a missing raw file is itself a provenance problem.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")

    energies_ry = [float(v) for v in _TOTAL_ENERGY_RE.findall(text)]
    total_energy_ry = energies_ry[-1] if energies_ry else None

    converged_match = _CONVERGED_RE.search(text)
    not_converged_match = _NOT_CONVERGED_RE.search(text)
    convergence_achieved = bool(converged_match)

    if converged_match:
        scf_iterations: int | None = int(converged_match.group(1))
    elif not_converged_match:
        scf_iterations = int(not_converged_match.group(1))
    else:
        scf_iterations = None

    iterations_seen = [int(v) for v in _ITERATION_RE.findall(text)]
    iterations_attempted = max(iterations_seen) if iterations_seen else None

    job_done = bool(_JOB_DONE_RE.search(text))
    # The single hard rule this parser exists to enforce: an energy is only trustworthy when
    # the run both converged and finished normally. A truncated or non-converged run may still
    # have a "total energy" line (from its last completed iteration) but it is not a result.
    energy_valid = convergence_achieved and job_done

    if not job_done:
        termination_reason = "truncated"
    elif convergence_achieved:
        termination_reason = "job_done"
    elif not_converged_match:
        termination_reason = "scf_not_converged"
    else:
        termination_reason = "job_done_unknown_convergence"

    ecutwfc_match = _ECUTWFC_RE.search(text)
    ecutrho_match = _ECUTRHO_RE.search(text)
    kpoints_match = _KPOINTS_RE.search(text)
    total_force_match = _TOTAL_FORCE_RE.search(text)
    pressure_match = _STRESS_PRESSURE_RE.search(text)
    wall_time_match = _WALL_TIME_RE.search(text)

    return {
        "parser": "qe_pw",
        "parser_version": PARSER_VERSION,
        "software": "Quantum ESPRESSO",
        "raw_path": str(path),
        "raw_sha256": _sha256_file(path),
        "energy_unit_conversion": ENERGY_UNIT_NOTE,
        "total_energy_ry": total_energy_ry,
        "total_energy_ev": total_energy_ry * RY_TO_EV if total_energy_ry is not None else None,
        "energy_valid": energy_valid,
        "convergence_achieved": convergence_achieved,
        "scf_iterations": scf_iterations,
        "iterations_attempted": iterations_attempted,
        "job_done": job_done,
        "termination_reason": termination_reason,
        "ecutwfc_ry": float(ecutwfc_match.group(1)) if ecutwfc_match else None,
        "ecutrho_ry": float(ecutrho_match.group(1)) if ecutrho_match else None,
        "num_k_points": int(kpoints_match.group(1)) if kpoints_match else None,
        "max_force_ry_per_au": _max_force_magnitude(text),
        "total_force_ry_per_au": float(total_force_match.group(1)) if total_force_match else None,
        "pressure_kbar": float(pressure_match.group(1)) if pressure_match else None,
        "wall_time_s": float(wall_time_match.group(1)) if wall_time_match else None,
        "warnings": [w.strip() for w in _WARNING_RE.findall(text)],
    }
