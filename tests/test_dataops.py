"""Tests for WP-11: scripts/picoclaw_core/dataops.py (data_read/data_stats/data_plot)."""

from __future__ import annotations

import json
import pathlib
import runpy
import sqlite3
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.dataops import DataOpsError, describe_dataset, generate_plot, read_dataset  # type: ignore  # noqa: E402


# ── read_dataset: csv ────────────────────────────────────────────────────────

def test_read_dataset_csv_infers_schema_and_sample(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("name,age,score\nAlice,30,9.5\nBob,25,8.0\nCarol,,7.2\n", encoding="utf-8")

    result = read_dataset(str(path))
    assert result["format"] == "csv"
    assert result["row_count"] == 3
    assert result["columns"] == ["name", "age", "score"]
    assert result["schema"]["age"] == ["int"]
    assert result["schema"]["score"] == ["float"]
    assert result["schema"]["name"] == ["string"]
    assert len(result["sample"]) == 3
    assert result["truncated"] is False


def test_read_dataset_tsv(tmp_path):
    path = tmp_path / "data.tsv"
    path.write_text("a\tb\n1\t2\n3\t4\n", encoding="utf-8")
    result = read_dataset(str(path))
    assert result["format"] == "tsv"
    assert result["row_count"] == 2


def test_read_dataset_respects_max_rows_and_reports_truncation(tmp_path):
    path = tmp_path / "data.csv"
    lines = ["id,value"] + [f"{i},{i * 2}" for i in range(100)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = read_dataset(str(path), max_rows=10)
    assert result["row_count"] == 10
    assert result["truncated"] is True

    result_full = read_dataset(str(path))
    assert result_full["row_count"] == 100
    assert result_full["truncated"] is False


def test_read_dataset_missing_file_raises(tmp_path):
    with pytest.raises(DataOpsError):
        read_dataset(str(tmp_path / "nope.csv"))


def test_read_dataset_unknown_extension_requires_explicit_format(tmp_path):
    path = tmp_path / "data.weird"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(DataOpsError):
        read_dataset(str(path))
    result = read_dataset(str(path), fmt="csv")
    assert result["row_count"] == 1


def test_read_dataset_unsupported_fmt_raises(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("a\n1\n", encoding="utf-8")
    with pytest.raises(DataOpsError):
        read_dataset(str(path), fmt="parquet")


# ── read_dataset: json / jsonl ───────────────────────────────────────────────

def test_read_dataset_json_array_of_objects(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps([{"x": 1, "y": 2}, {"x": 3, "y": 4}]), encoding="utf-8")
    result = read_dataset(str(path))
    assert result["format"] == "json"
    assert result["row_count"] == 2
    assert set(result["columns"]) == {"x", "y"}


def test_read_dataset_json_single_object_becomes_one_row(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps({"x": 1, "y": 2}), encoding="utf-8")
    result = read_dataset(str(path))
    assert result["row_count"] == 1


def test_read_dataset_json_invalid_root_raises(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    result = read_dataset(str(path))
    assert result["row_count"] == 0  # non-dict items are filtered out, not an error


def test_read_dataset_json_scalar_root_raises(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps("just a string"), encoding="utf-8")
    with pytest.raises(DataOpsError):
        read_dataset(str(path))


def test_read_dataset_jsonl(tmp_path):
    path = tmp_path / "data.jsonl"
    path.write_text('{"a": 1}\n{"a": 2}\n\n{"a": 3}\n', encoding="utf-8")
    result = read_dataset(str(path))
    assert result["format"] == "jsonl"
    assert result["row_count"] == 3


# ── read_dataset: sqlite ─────────────────────────────────────────────────────

@pytest.fixture
def sqlite_db(tmp_path):
    db_path = tmp_path / "data.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE readings (id INTEGER, temp REAL)")
    con.executemany("INSERT INTO readings VALUES (?, ?)", [(1, 20.5), (2, 21.0), (3, None)])
    con.commit()
    con.close()
    return db_path


def test_read_dataset_sqlite_default_table(sqlite_db):
    result = read_dataset(str(sqlite_db))
    assert result["format"] == "sqlite"
    assert result["source"] == "readings"
    assert result["row_count"] == 3
    assert set(result["columns"]) == {"id", "temp"}


def test_read_dataset_sqlite_unknown_table_raises(sqlite_db):
    with pytest.raises(DataOpsError):
        read_dataset(str(sqlite_db), table="nope")


def test_read_dataset_sqlite_no_tables_raises(tmp_path):
    db_path = tmp_path / "empty.db"
    sqlite3.connect(db_path).close()
    with pytest.raises(DataOpsError):
        read_dataset(str(db_path))


# ── read_dataset: xlsx (graceful degradation without openpyxl) ──────────────

def test_read_dataset_xlsx_degrades_cleanly_without_openpyxl(tmp_path, monkeypatch):
    # `_read_xlsx_rows` does a local `import openpyxl`; setting the module to None in
    # sys.modules forces that import to raise ImportError even on a machine that has the
    # package installed, so this test is meaningful with or without openpyxl present.
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    path = tmp_path / "data.xlsx"
    path.write_bytes(b"not a real xlsx, just needs to exist")
    with pytest.raises(DataOpsError, match="openpyxl"):
        read_dataset(str(path))


# ── describe_dataset ─────────────────────────────────────────────────────────

def test_describe_dataset_numeric_column_stats(tmp_path):
    path = tmp_path / "data.csv"
    rows = "\n".join(["10"] * 20 + ["1000"])
    path.write_text(f"value\n{rows}\n", encoding="utf-8")
    result = describe_dataset(str(path))
    col = result["columns"]["value"]
    assert col["type"] == "numeric"
    assert col["count"] == 21
    assert col["null_count"] == 0
    assert col["min"] == 10.0
    assert col["max"] == 1000.0
    assert col["outlier_count"] == 1  # the single 1000 stands well outside the cluster of 10s


def test_describe_dataset_string_column_top_values(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("color\nred\nred\nblue\ngreen\nred\n", encoding="utf-8")
    result = describe_dataset(str(path))
    col = result["columns"]["color"]
    assert col["type"] == "string"
    assert col["top_values"][0] == {"value": "red", "count": 3}


def test_describe_dataset_counts_nulls(tmp_path):
    # A blank CSV cell (not a fully blank line, which csv.DictReader skips outright) is how a
    # null actually shows up in a row that's otherwise populated.
    path = tmp_path / "data.csv"
    path.write_text("value,other\n1,a\n,b\n3,c\n", encoding="utf-8")
    result = describe_dataset(str(path))
    assert result["columns"]["value"]["null_count"] == 1
    assert result["columns"]["value"]["count"] == 3


def test_describe_dataset_mixed_column_treated_as_string(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("value\n1\nabc\n3\n", encoding="utf-8")
    result = describe_dataset(str(path))
    assert result["columns"]["value"]["type"] == "string"


def test_describe_dataset_missing_file_raises(tmp_path):
    with pytest.raises(DataOpsError):
        describe_dataset(str(tmp_path / "nope.csv"))


# ── generate_plot ─────────────────────────────────────────────────────────────

def test_generate_plot_writes_svg_and_paired_generator_script(tmp_path):
    rows = [{"x": i, "y": i * i} for i in range(5)]
    out_path = tmp_path / "plot.svg"
    result = generate_plot(rows, "x", "y", str(out_path), title="Squares", source_path="synthetic")

    assert out_path.is_file()
    assert "<svg" in out_path.read_text(encoding="utf-8")
    assert result["backend"] == "svg-fallback"
    assert result["points"] == 5

    script_path = pathlib.Path(result["generator_script"])
    assert script_path == out_path.with_suffix(".py")
    assert script_path.is_file()
    assert "DATA = " in script_path.read_text(encoding="utf-8")


def test_generate_plot_regenerator_script_reproduces_identical_svg(tmp_path):
    rows = [{"x": i, "y": (i - 2) ** 2} for i in range(6)]
    out_path = tmp_path / "plot.svg"
    result = generate_plot(rows, "x", "y", str(out_path), title="Parabola")

    original_bytes = out_path.read_bytes()
    out_path.unlink()
    assert not out_path.exists()

    runpy.run_path(result["generator_script"], run_name="__main__")

    assert out_path.is_file()
    assert out_path.read_bytes() == original_bytes


def test_generate_plot_regenerator_script_survives_windows_style_source_path(tmp_path):
    # A source_path like "C:\Users\..." embeds "\U" right where Python parses a triple-quoted
    # docstring -- if it isn't escaped/converted, running the generated script raises a
    # SyntaxError (\U starts a \UXXXXXXXX unicode escape). This is exactly the shape of path
    # picoclaw.py's cmd_data_plot passes as source_path on a real Windows machine.
    rows = [{"x": i, "y": i * 2} for i in range(4)]
    out_path = tmp_path / "plot.svg"
    windows_like_source = r"C:\Users\someone\AppData\Local\Temp\data.csv"
    result = generate_plot(rows, "x", "y", str(out_path), source_path=windows_like_source)

    script_text = pathlib.Path(result["generator_script"]).read_text(encoding="utf-8")
    compile(script_text, result["generator_script"], "exec")  # raises SyntaxError if unescaped

    original_bytes = out_path.read_bytes()
    out_path.unlink()
    runpy.run_path(result["generator_script"], run_name="__main__")
    assert out_path.read_bytes() == original_bytes


def test_generate_plot_ignores_non_numeric_rows(tmp_path):
    rows = [{"x": "a", "y": "b"}, {"x": 1, "y": 2}, {"x": 2, "y": 4}]
    result = generate_plot(rows, "x", "y", str(tmp_path / "plot.svg"))
    assert result["points"] == 2


def test_generate_plot_requires_at_least_two_points(tmp_path):
    with pytest.raises(DataOpsError):
        generate_plot([{"x": 1, "y": 1}], "x", "y", str(tmp_path / "plot.svg"))


def test_generate_plot_png_without_matplotlib_raises_clear_error(tmp_path):
    with pytest.raises(DataOpsError, match="matplotlib"):
        generate_plot([{"x": 1, "y": 1}, {"x": 2, "y": 2}], "x", "y", str(tmp_path / "plot.png"))
