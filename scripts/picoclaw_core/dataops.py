"""
WP-11: read/describe CSV/TSV/JSON/JSONL/SQLite/XLSX datasets and generate reproducible plots.

Deliberately stdlib-only for every format except XLSX (csv/json/sqlite3/statistics) -- the plan
flagged pandas/matplotlib as an unmeasured bundle-size risk for the PyInstaller sidecar
("[decisao no WP] medir; alternativa: modulo roda como script Python..."), so this ships the
documented stdlib alternative instead of adding pandas as a hard dependency. XLSX has no stdlib
reader, so it pulls in openpyxl only if installed, degrading with the same clear error message
`cmd_excel_create` already uses when the optional dependency is missing.

Plotting mirrors picoclaw.py's existing `cmd_plot_generate` (matplotlib with an SVG fallback) but
additionally writes a self-contained, paired `.py` generator script with the extracted (x, y)
points embedded as a literal -- "regenerate the plot" then never depends on the original source
file still existing or being unchanged, which is what the plan's acceptance criterion
("todo grafico tem script .py par que o regenera identico") actually requires.

No true chunked/streaming aggregation: rows are read into memory up to an optional `max_rows`
cap. For the ~100k-row CSV case the plan's acceptance criterion targets, the stdlib csv reader is
already comfortably under the 10s budget with a plain in-memory list; true streaming statistics
(running mean/stdev without materializing rows) was judged not worth the added complexity here,
and `max_rows` exists as the safety valve for pathologically large files instead.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any

SUPPORTED_FORMATS = {"csv", "tsv", "json", "jsonl", "sqlite", "xlsx"}
_EXTENSION_TO_FORMAT = {
    "csv": "csv", "tsv": "tsv", "json": "json", "jsonl": "jsonl", "ndjson": "jsonl",
    "db": "sqlite", "sqlite": "sqlite", "sqlite3": "sqlite", "xlsx": "xlsx",
}


class DataOpsError(ValueError):
    """Raised for an unreadable/malformed dataset, an unknown format/table/sheet, or an
    insufficient number of numeric points to plot."""


def _detect_format(path: str, fmt: str | None) -> str:
    if fmt:
        fmt = fmt.lower()
        if fmt not in SUPPORTED_FORMATS:
            raise DataOpsError(f"Unsupported format: {fmt!r} (must be one of {sorted(SUPPORTED_FORMATS)})")
        return fmt
    ext = Path(path).suffix.lower().lstrip(".")
    if ext not in _EXTENSION_TO_FORMAT:
        raise DataOpsError(f"Cannot infer format from extension {ext!r}; pass fmt explicitly")
    return _EXTENSION_TO_FORMAT[ext]


def _infer_value_type(value: Any) -> str:
    if value is None or value == "":
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        try:
            int(value)
            return "int"
        except ValueError:
            pass
        try:
            float(value)
            return "float"
        except ValueError:
            pass
        return "string"
    return "string"


def _read_csv_rows(path: str, delimiter: str, max_rows: int | None) -> tuple[list[str], list[dict[str, Any]], bool]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        columns = reader.fieldnames or []
        rows: list[dict[str, Any]] = []
        truncated = False
        for row in reader:
            if max_rows is not None and len(rows) >= max_rows:
                truncated = True
                break
            rows.append(row)
    return columns, rows, truncated


def _read_json_rows(path: str, max_rows: int | None) -> tuple[list[str], list[dict[str, Any]], bool]:
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, list):
        rows = [r for r in data if isinstance(r, dict)]
    elif isinstance(data, dict):
        rows = [data]
    else:
        raise DataOpsError("JSON root must be an object or an array of objects")
    truncated = max_rows is not None and len(rows) > max_rows
    if truncated:
        rows = rows[:max_rows]
    columns = list(dict.fromkeys(k for r in rows for k in r.keys()))
    return columns, rows, truncated


def _read_jsonl_rows(path: str, max_rows: int | None) -> tuple[list[str], list[dict[str, Any]], bool]:
    rows: list[dict[str, Any]] = []
    truncated = False
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if max_rows is not None and len(rows) >= max_rows:
                truncated = True
                break
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
    columns = list(dict.fromkeys(k for r in rows for k in r.keys()))
    return columns, rows, truncated


def _read_sqlite_rows(path: str, table: str | None, max_rows: int | None) -> tuple[str, list[str], list[dict[str, Any]], bool]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if not tables:
            raise DataOpsError("No tables found in SQLite database")
        chosen = table or tables[0]
        if chosen not in tables:
            raise DataOpsError(f"Unknown table {chosen!r}; available: {tables}")
        limit_clause = f" LIMIT {int(max_rows) + 1}" if max_rows is not None else ""
        cur = con.execute(f'SELECT * FROM "{chosen}"{limit_clause}')
        fetched = [dict(r) for r in cur.fetchall()]
        columns = [d[0] for d in cur.description]
        truncated = max_rows is not None and len(fetched) > max_rows
        rows = fetched[:max_rows] if truncated else fetched
        return chosen, columns, rows, truncated
    finally:
        con.close()


def _read_xlsx_rows(path: str, sheet: str | None, max_rows: int | None) -> tuple[str, list[str], list[dict[str, Any]], bool]:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise DataOpsError("openpyxl not available - rebuild sidecar with openpyxl installed") from exc

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header = list(next(rows_iter))
    except StopIteration:
        return ws.title, [], [], False

    columns = [str(h) if h is not None else f"col_{i}" for i, h in enumerate(header)]
    rows: list[dict[str, Any]] = []
    truncated = False
    for values in rows_iter:
        if max_rows is not None and len(rows) >= max_rows:
            truncated = True
            break
        rows.append({col: values[i] if i < len(values) else None for i, col in enumerate(columns)})
    return ws.title, columns, rows, truncated


def _load_rows(
    path: str, fmt: str | None, table: str | None, sheet: str | None, max_rows: int | None,
) -> tuple[str, str, list[str], list[dict[str, Any]], bool]:
    if not Path(path).is_file():
        raise DataOpsError(f"File not found: {path}")

    resolved_fmt = _detect_format(path, fmt)
    source = ""

    if resolved_fmt in ("csv", "tsv"):
        delimiter = "\t" if resolved_fmt == "tsv" else ","
        columns, rows, truncated = _read_csv_rows(path, delimiter, max_rows)
    elif resolved_fmt == "json":
        columns, rows, truncated = _read_json_rows(path, max_rows)
    elif resolved_fmt == "jsonl":
        columns, rows, truncated = _read_jsonl_rows(path, max_rows)
    elif resolved_fmt == "sqlite":
        source, columns, rows, truncated = _read_sqlite_rows(path, table, max_rows)
    elif resolved_fmt == "xlsx":
        source, columns, rows, truncated = _read_xlsx_rows(path, sheet, max_rows)
    else:  # pragma: no cover - _detect_format already validates this
        raise DataOpsError(f"Unsupported format: {resolved_fmt!r}")

    return resolved_fmt, source, columns, rows, truncated


def read_rows(
    path: str,
    fmt: str | None = None,
    table: str | None = None,
    sheet: str | None = None,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """Return every row (up to `max_rows`) as plain dicts -- e.g. to feed into `generate_plot`,
    which needs actual data, not the bounded `sample` that `read_dataset` returns for display.
    """
    _, _, _, rows, _ = _load_rows(path, fmt, table, sheet, max_rows)
    return rows


def read_dataset(
    path: str,
    fmt: str | None = None,
    sample_rows: int = 10,
    table: str | None = None,
    sheet: str | None = None,
    max_rows: int | None = None,
) -> dict[str, Any]:
    resolved_fmt, source, columns, rows, truncated = _load_rows(path, fmt, table, sheet, max_rows)

    schema: dict[str, list[str]] = {}
    for col in columns:
        types_seen = {_infer_value_type(r.get(col)) for r in rows[:500]}
        types_seen.discard("null")
        schema[col] = sorted(types_seen) or ["string"]

    return {
        "format": resolved_fmt,
        "source": source,
        "columns": columns,
        "row_count": len(rows),
        "truncated": truncated,
        "schema": schema,
        "sample": rows[:sample_rows],
    }


def describe_dataset(
    path: str,
    fmt: str | None = None,
    table: str | None = None,
    sheet: str | None = None,
    max_rows: int | None = None,
) -> dict[str, Any]:
    resolved_fmt, source, columns, rows, truncated = _load_rows(path, fmt, table, sheet, max_rows)
    total = len(rows)

    columns_stats: dict[str, dict[str, Any]] = {}
    for col in columns:
        values = [r.get(col) for r in rows]
        non_null = [v for v in values if v is not None and v != ""]
        null_count = total - len(non_null)

        numeric: list[float] = []
        for v in non_null:
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                numeric.append(float(v))
            elif isinstance(v, str):
                try:
                    numeric.append(float(v))
                except ValueError:
                    pass

        col_stats: dict[str, Any] = {
            "count": total,
            "null_count": null_count,
            "distinct_count": len({str(v) for v in non_null}),
        }

        if non_null and len(numeric) == len(non_null):
            mean = statistics.fmean(numeric)
            stdev = statistics.pstdev(numeric) if len(numeric) > 1 else 0.0
            col_stats.update({
                "type": "numeric",
                "min": min(numeric),
                "max": max(numeric),
                "mean": mean,
                "stdev": stdev,
                "outlier_count": sum(1 for v in numeric if stdev > 0 and abs(v - mean) > 3 * stdev),
            })
        else:
            counts: dict[str, int] = {}
            for v in non_null:
                key = str(v)
                counts[key] = counts.get(key, 0) + 1
            top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:3]
            col_stats.update({
                "type": "string",
                "top_values": [{"value": k, "count": c} for k, c in top],
            })

        columns_stats[col] = col_stats

    return {
        "format": resolved_fmt,
        "source": source,
        "row_count": total,
        "truncated": truncated,
        "columns": columns_stats,
    }


# ── plotting (matplotlib with SVG fallback + paired regenerator script) ─────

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
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">
  <rect width="100%" height="100%" fill="white"/>
  <text x="{pad}" y="30" font-size="18" fill="#111">{title}</text>
  <text x="{width/2:.0f}" y="{height-15}" font-size="13" fill="#333" text-anchor="middle">{x_label}</text>
  <line x1="{pad}" y1="{height-pad}" x2="{width-pad}" y2="{height-pad}" stroke="#333"/>
  <line x1="{pad}" y1="{pad}" x2="{pad}" y2="{height-pad}" stroke="#333"/>
  <polyline fill="none" stroke="#2563eb" stroke-width="2" points="{poly}"/>
</svg>'''
    Path(out_path).write_text(svg, encoding="utf-8")


def _display_path(path: str) -> str:
    """Forward-slash form for human-readable text embedded in a *generated* Python file's
    docstring. A Windows path's backslashes (e.g. "C:\\Users\\...") would otherwise land in that
    file's own triple-quoted string as literal escape sequences -- "\\U" in particular gets
    parsed as the start of a \\UXXXXXXXX unicode escape and raises a SyntaxError when the
    generated script is later run. Forward slashes sidestep this entirely and are valid on
    Windows too.
    """
    return path.replace("\\", "/") if path else path


def _write_generator_script(
    out_path: str, points: list[tuple[float, float]], x_key: str, y_key: str, title: str, source_path: str,
) -> str:
    scripts_dir = str(Path(__file__).resolve().parent.parent)
    script_path = str(Path(out_path).with_suffix(".py"))
    content = f'''"""Auto-generated by picoclaw_core.dataops.generate_plot.

Rerunning this file regenerates the figure at {_display_path(out_path)} identically from the data
embedded below -- it does not re-read the original source file, so it stays reproducible even if
that file later changes or is deleted.

Origin:
  source file: {_display_path(source_path) or "(rows passed directly; no source file)"}
  x field    : {x_key}
  y field    : {y_key}
  title      : {title}
  generated at (ms since epoch): {int(time.time() * 1000)}
"""

import sys

sys.path.insert(0, {scripts_dir!r})

from picoclaw_core.dataops import generate_plot

DATA = {json.dumps(points)}

if __name__ == "__main__":
    rows = [{{{x_key!r}: x, {y_key!r}: y}} for x, y in DATA]
    generate_plot(rows, {x_key!r}, {y_key!r}, {out_path!r}, title={title!r}, source_path={source_path!r})
'''
    Path(script_path).write_text(content, encoding="utf-8")
    return script_path


def generate_plot(
    rows: list[dict[str, Any]],
    x_key: str,
    y_key: str,
    out_path: str,
    title: str = "Data Plot",
    source_path: str = "",
) -> dict[str, Any]:
    points: list[tuple[float, float]] = []
    for row in rows:
        try:
            xv = float(row.get(x_key))
            yv = float(row.get(y_key))
        except (TypeError, ValueError):
            continue
        points.append((xv, yv))

    if len(points) < 2:
        raise DataOpsError("Need at least 2 numeric (x, y) points to plot")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    fmt = "svg" if str(out_path).lower().endswith(".svg") else "png"
    backend = "matplotlib"
    try:
        import matplotlib.pyplot as plt  # type: ignore

        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        plt.figure(figsize=(9, 4.5))
        plt.plot(xs, ys, marker="o")
        plt.title(title)
        plt.xlabel(x_key)
        plt.ylabel(y_key)
        plt.grid(alpha=0.25)
        plt.tight_layout()
        plt.savefig(out_path, format=fmt)
        plt.close()
    except Exception:
        if fmt != "svg":
            raise DataOpsError("matplotlib unavailable; use a .svg output path for the fallback renderer")
        backend = "svg-fallback"
        _fallback_svg(points, out_path, title, x_key, y_key)

    script_path = _write_generator_script(out_path, points, x_key, y_key, title, source_path)

    return {
        "path": str(out_path),
        "generator_script": script_path,
        "backend": backend,
        "points": len(points),
    }
