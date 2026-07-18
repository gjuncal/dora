"""
WP-25 (basic, second format): parser for LAMMPS log thermo output. MD is out of scope for the
masters thesis until Gate 3 opens (see docs/PLANO_..._MESTRADO.md section 5.4), so this only
covers the thermo table + whether each run block finished ("Loop time" printed) -- enough to
know a run's basic trajectory of energy/temperature/pressure without inventing anything QE-
specific like convergence semantics, which do not apply to MD.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

PARSER_VERSION = "1.0"

_LOOP_TIME_RE = re.compile(r"^Loop time of", re.MULTILINE)


def _sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _looks_like_thermo_header(line: str) -> list[str] | None:
    tokens = line.split()
    if len(tokens) < 2:
        return None
    if tokens[0] not in ("Step", "step"):
        return None
    if not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_/\[\]]*", tok) for tok in tokens):
        return None
    return tokens


def _parse_thermo_blocks(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    blocks: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        header = _looks_like_thermo_header(lines[i])
        if header is None:
            i += 1
            continue

        rows: list[dict[str, float]] = []
        j = i + 1
        while j < len(lines):
            tokens = lines[j].split()
            if len(tokens) != len(header):
                break
            try:
                values = [float(t) for t in tokens]
            except ValueError:
                break
            rows.append(dict(zip(header, values)))
            j += 1

        finished = bool(_LOOP_TIME_RE.search("\n".join(lines[j : j + 5])))
        blocks.append({"columns": header, "steps": rows, "finished": finished})
        i = j + 1
    return blocks


def parse_lammps_log(path: str | Path) -> dict[str, Any]:
    """Parse a LAMMPS log file's thermo table(s). Raises FileNotFoundError if `path` does not
    exist. Returns one entry per run/thermo block found (a log can contain several `run`
    commands), each with its own `finished` flag ("Loop time of ..." was printed nearby).
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    blocks = _parse_thermo_blocks(text)

    return {
        "parser": "lammps_log",
        "parser_version": PARSER_VERSION,
        "software": "LAMMPS",
        "raw_path": str(path),
        "raw_sha256": _sha256_file(path),
        "run_count": len(blocks),
        "runs": blocks,
        "all_runs_finished": bool(blocks) and all(b["finished"] for b in blocks),
    }
