"""
WP-27: traceable reports and figures generated from the calculation database (WP-26), each
artifact citing its evidence (calculation id + output sha256 from provenance, WP-24) rather than
loose text -- the masters-thesis writing rule this WP exists to enforce.

Three report kinds:
  - "adsorption_table": one row per system, only for calculations already in state `analisado`
    AND `converged=True`. The sign convention of the energy column is declared explicitly in the
    report header (see SIGN_CONVENTION_NOTE) since a real adsorption energy (E_ads = E_complex -
    E_isolated_site - E_isolated_molecule) needs a reference-energy pipeline this repo does not
    have yet (blocked on the still-undefined DFT parameters, WP-23) -- `calculations.energy_ev` is
    reported as-is, not silently reinterpreted as E_ads.
  - "convergence": a simple x/y figure (e.g. cutoff vs energy) for an explicit, caller-chosen
    series of calculation ids -- same matplotlib-with-SVG-fallback backend as picoclaw's existing
    `cmd_plot_generate`, plus a paired generator script and a metadata JSON (origin calc ids, git
    hash, timestamp) so the figure is regenerable.
  - "progress": a markdown status snapshot of the calcdb board (counts per state) plus the most
    recently updated analyses.

Every generated report can optionally be registered into ProvenanceStore (kind "figure" for the
convergence image, "analysis" for the two markdown reports), linking back to the calculation ids
it was built from via parent_ids.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .calcdb import CalcDB, CalcDBError, CalculationRecord

SIGN_CONVENTION_NOTE = (
    "Convencao de sinal: a coluna E (eV) e o valor bruto de calculations.energy_ev para este "
    "calculo, nao uma energia de adsorcao calculada. A definicao completa de E_ads = E_complexo - "
    "E_sitio_isolado - E_molecula_isolada depende de uma pipeline de energias de referencia e de "
    "parametros de DFT ainda nao definidos com o orientador (WP-23); ate la, valores menores (mais "
    "negativos) indicam configuracoes de menor energia total, nao adsorcao confirmada."
)


class ReportError(ValueError):
    """Raised for invalid report input (e.g. an unconverged/unanalysed calc requested for a
    results table, or an unknown calculation id in a convergence series)."""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _short_hash(value: str, length: int = 12) -> str:
    return value[:length] if value else ""


def _eligible_for_results(rec: CalculationRecord) -> bool:
    return rec.state in ("analisado", "citado") and rec.converged is True


def _output_sha256(rec: CalculationRecord, prov_store: Any | None) -> str:
    if not rec.prov_output_id or prov_store is None:
        return ""
    prov_rec = prov_store.get(rec.prov_output_id)
    return prov_rec.output_sha256 if prov_rec else ""


def _dedup_prov_parent_ids(records: list[CalculationRecord]) -> list[str]:
    """prov_records.parent_ids must reference other prov_records ids (see WP-24), so a report's
    own provenance record chains to each source calculation's `prov_output_id` -- never the
    calc_db id itself, which lives in a different table/id-space.
    """
    seen: list[str] = []
    for rec in records:
        if rec.prov_output_id and rec.prov_output_id not in seen:
            seen.append(rec.prov_output_id)
    return seen


# ── adsorption_table ─────────────────────────────────────────────────────────

def generate_adsorption_table(calc_db: CalcDB, prov_store: Any | None = None) -> dict[str, Any]:
    """Only `analisado`/`citado` + `converged=True` calculations are ever included -- this is the
    hard rule the plan's "Testes obrigatorios" line demands: unconverged calculations never enter
    a results table, no matter what other fields are set.
    """
    all_records = calc_db.list(limit=1_000_000)
    rows = [r for r in all_records if _eligible_for_results(r)]
    excluded = len(all_records) - len(rows)

    lines = [
        "# Tabela de energias (matriz de calculos)",
        "",
        SIGN_CONVENTION_NOTE,
        "",
        f"Calculos incluidos: {len(rows)}. Excluidos (nao analisado ou nao convergido): {excluded}.",
        "",
        "| id | label | molecula | material | terminacao | sitio | orientacao | carga | E (eV) | output_sha256 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    table_rows = []
    for rec in rows:
        sha = _output_sha256(rec, prov_store)
        table_rows.append({
            "id": rec.id,
            "label": rec.label,
            "system": rec.system,
            "energy_ev": rec.energy_ev,
            "output_sha256": sha,
        })
        sys_ = rec.system
        lines.append(
            f"| {rec.id} | {rec.label} | {sys_.get('molecula', '')} | {sys_.get('material', '')} | "
            f"{sys_.get('terminacao', '')} | {sys_.get('sitio', '')} | {sys_.get('orientacao', '')} | "
            f"{sys_.get('carga', '')} | {rec.energy_ev if rec.energy_ev is not None else ''} | "
            f"{_short_hash(sha)} |"
        )

    return {
        "markdown": "\n".join(lines) + "\n",
        "rows": table_rows,
        "excluded_count": excluded,
        "source_calc_ids": [r.id for r in rows],
        "prov_parent_ids": _dedup_prov_parent_ids(rows),
    }


# ── convergence figure ───────────────────────────────────────────────────────

_LEADING_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _parse_leading_number(value: str) -> float | None:
    match = _LEADING_NUMBER_RE.search(value or "")
    return float(match.group()) if match else None


def _fallback_svg(points: list[tuple[float, float]], out_path: str, title: str, x_label: str, y_label: str) -> None:
    width, height = 900, 500
    pad = 60
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    dx = (max_x - min_x) if max_x != min_x else 1.0
    dy = (max_y - min_y) if max_y != min_y else 1.0

    def map_pt(x: float, y: float) -> tuple[float, float]:
        px = pad + ((x - min_x) / dx) * (width - 2 * pad)
        py = height - pad - ((y - min_y) / dy) * (height - 2 * pad)
        return px, py

    ordered = sorted(points)
    poly = " ".join(f"{map_pt(x, y)[0]:.2f},{map_pt(x, y)[1]:.2f}" for x, y in ordered)
    dots = "".join(f'<circle cx="{map_pt(x, y)[0]:.2f}" cy="{map_pt(x, y)[1]:.2f}" r="4" fill="#2563eb"/>' for x, y in ordered)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">
  <rect width="100%" height="100%" fill="white"/>
  <text x="{pad}" y="30" font-size="18" fill="#111">{title}</text>
  <text x="{width/2:.0f}" y="{height-15}" font-size="13" fill="#333" text-anchor="middle">{x_label}</text>
  <text x="15" y="{height/2:.0f}" font-size="13" fill="#333" transform="rotate(-90 15,{height/2:.0f})" text-anchor="middle">{y_label}</text>
  <line x1="{pad}" y1="{height-pad}" x2="{width-pad}" y2="{height-pad}" stroke="#333"/>
  <line x1="{pad}" y1="{pad}" x2="{pad}" y2="{height-pad}" stroke="#333"/>
  <polyline fill="none" stroke="#2563eb" stroke-width="2" points="{poly}"/>
  {dots}
</svg>'''
    Path(out_path).write_text(svg, encoding="utf-8")


def generate_convergence_figure(
    calc_db: CalcDB,
    calc_ids: list[str],
    out_path: str,
    *,
    x_field: str = "cutoffs",
    title: str = "Convergencia",
) -> dict[str, Any]:
    """Plots `x_field` (parsed as a leading number from method_json[x_field], e.g. cutoffs
    "60/480" -> 60.0) against `energy_ev` for an explicit, caller-chosen series of calculation
    ids. Every id must already be `analisado`/`citado` + `converged=True` -- same results-table
    rule as `generate_adsorption_table`, just per-id instead of a bulk filter.
    """
    if len(calc_ids) < 2:
        raise ReportError("Need at least 2 calculation ids to plot a convergence series")

    points: list[tuple[float, float]] = []
    records: list[CalculationRecord] = []
    for calc_id in calc_ids:
        rec = calc_db.get(calc_id)
        if rec is None:
            raise ReportError(f"Unknown calculation id: {calc_id!r}")
        if not _eligible_for_results(rec):
            raise ReportError(
                f"Calculation {calc_id!r} is not eligible for a results figure "
                f"(state={rec.state!r}, converged={rec.converged!r}); must be analisado/citado + converged"
            )
        x_value = _parse_leading_number(rec.method.get(x_field, ""))
        if x_value is None or rec.energy_ev is None:
            raise ReportError(f"Calculation {calc_id!r} is missing a numeric {x_field!r} or energy_ev")
        points.append((x_value, rec.energy_ev))
        records.append(rec)

    fmt = "svg" if str(out_path).lower().endswith(".svg") else "png"
    backend = "matplotlib"
    try:
        import matplotlib.pyplot as plt  # type: ignore

        xs = [p[0] for p in sorted(points)]
        ys = [p[1] for p in sorted(points)]
        plt.figure(figsize=(9, 4.5))
        plt.plot(xs, ys, marker="o")
        plt.title(title)
        plt.xlabel(x_field)
        plt.ylabel("energy_ev")
        plt.grid(alpha=0.25)
        plt.tight_layout()
        plt.savefig(out_path, format=fmt)
        plt.close()
    except Exception:
        if fmt != "svg":
            raise ReportError("matplotlib unavailable; use a .svg output path for the fallback renderer")
        backend = "svg-fallback"
        _fallback_svg(points, out_path, title, x_field, "energy_ev")

    metadata = {
        "title": title,
        "x_field": x_field,
        "y_field": "energy_ev",
        "backend": backend,
        "generated_at": _now_ms(),
        "source_calc_ids": calc_ids,
        "points": [{"x": x, "y": y} for x, y in points],
    }
    meta_path = str(out_path) + ".meta.json"
    Path(meta_path).write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "path": str(out_path),
        "metadata_path": meta_path,
        "metadata": metadata,
        "source_calc_ids": calc_ids,
        "prov_parent_ids": _dedup_prov_parent_ids(records),
    }


# ── progress report ──────────────────────────────────────────────────────────

def generate_progress_report(calc_db: CalcDB, recent_limit: int = 20) -> dict[str, Any]:
    board = calc_db.board()
    all_records = calc_db.list(limit=1_000_000)
    recent = sorted(
        (r for r in all_records if r.state in ("analisado", "citado")),
        key=lambda r: r.updated_at,
        reverse=True,
    )[:recent_limit]

    lines = ["# Relatorio de progresso", "", "## Board (contagem por estado)", ""]
    for state in sorted(board.keys()):
        lines.append(f"- {state}: {board[state]}")

    lines += ["", "## Analises mais recentes", "", "| id | label | state | updated_at |", "|---|---|---|---|"]
    for rec in recent:
        lines.append(f"| {rec.id} | {rec.label} | {rec.state} | {rec.updated_at} |")

    return {
        "markdown": "\n".join(lines) + "\n",
        "board": board,
        "recent": [r.to_dict() for r in recent],
        "source_calc_ids": [r.id for r in recent],
        "prov_parent_ids": _dedup_prov_parent_ids(recent),
    }
