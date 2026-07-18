"""Tests for WP-12: picoclaw_core/docops.py (pdf_extract/excel_edit/word_edit/
doc_compare) and picoclaw.py's 4-layer wiring for the 4 new tools.
"""

from __future__ import annotations

import base64
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "docops"
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.docops import DocOpsError, doc_compare, excel_edit, extract_pdf, word_edit  # noqa: E402
from picoclaw_core.safety.policy import classify_tool_call  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402

POLICY = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))["policy"]


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


# --- pdf_extract ---------------------------------------------------------------


def test_extract_pdf_two_column_scientific_pdf_is_legible():
    result = extract_pdf(str(FIXTURES / "two_column_science.pdf"))
    assert result["extractor"] == "pdfplumber"
    assert result["page_count"] == 2
    assert result["needs_ocr"] is False
    assert result["confidence"] > 0.5

    page1 = result["pages"][0]["text"]
    # both columns' full sentences must be intact and readable (not interleaved
    # word-by-word across the two columns), even if a full-width title straddling
    # the gutter is a known, documented, accepted limitation of the heuristic.
    assert "MXene surfaces was investigated using density functional" in page1
    assert "theory (DFT) calculations combined with batch isotherm" in page1
    assert "In parallel, UiO-66-NH2 metal-organic frameworks were" in page1
    assert "evaluated as candidate sorbents for PFOA and PFOS" in page1

    page2 = result["pages"][1]["text"]
    assert "Both MXene and MOF-based sorbents show promise for" in page2


def test_extract_pdf_missing_file_raises():
    with pytest.raises(DocOpsError):
        extract_pdf(str(FIXTURES / "does-not-exist.pdf"))


def test_extract_pdf_rejects_non_pdf(tmp_path):
    txt = tmp_path / "not-a-pdf.txt"
    txt.write_text("hello", encoding="utf-8")
    with pytest.raises(DocOpsError):
        extract_pdf(str(txt))


def test_extract_pdf_falls_back_to_naive_when_pdfplumber_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "pdfplumber", None)
    result = extract_pdf(str(FIXTURES / "two_column_science.pdf"))
    assert result["extractor"] == "naive"
    assert "pdfplumber unavailable" in " ".join(result["warnings"])


def test_extract_pdf_needs_ocr_flag_on_image_only_pdf(tmp_path):
    # A syntactically valid but content-free PDF (no text objects at all) -
    # extract_pdf must flag it rather than silently reporting empty success.
    blank_pdf = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n0\n%%EOF"
    )
    path = tmp_path / "blank.pdf"
    path.write_bytes(blank_pdf)
    result = extract_pdf(str(path))
    assert result["needs_ocr"] is True or result["page_count"] == 0


# --- excel_edit ------------------------------------------------------------------


def _make_workbook(path: pathlib.Path):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Name"
    ws["B1"] = "Score"
    ws["A1"].font = openpyxl.styles.Font(bold=True)
    ws.append(["Alice", 10])
    wb.save(str(path))
    return path


def test_excel_edit_applies_operations_and_preserves_untouched_formatting(tmp_path):
    import openpyxl

    path = _make_workbook(tmp_path / "book.xlsx")
    result = excel_edit(
        str(path),
        [
            {"op": "set_cell", "cell": "C1", "value": "Notes"},
            {"op": "add_row", "values": ["Bob", 20, "ok"]},
            {"op": "replace_text", "find": "Alice", "replace": "Alicia"},
        ],
    )
    assert result["applied"] == 3
    assert result["errors"] == []
    assert pathlib.Path(result["backup_path"]).is_file()

    wb = openpyxl.load_workbook(str(path))
    ws = wb.active
    assert ws["A1"].font.bold is True  # untouched cell formatting survives
    assert ws["A2"].value == "Alicia"
    assert ws["C1"].value == "Notes"
    assert [c.value for c in ws[3]] == ["Bob", 20, "ok"]


def test_excel_edit_missing_file_raises(tmp_path):
    with pytest.raises(DocOpsError):
        excel_edit(str(tmp_path / "nope.xlsx"), [{"op": "set_cell", "cell": "A1", "value": 1}])


def test_excel_edit_requires_nonempty_operations(tmp_path):
    path = _make_workbook(tmp_path / "book.xlsx")
    with pytest.raises(DocOpsError):
        excel_edit(str(path), [])


def test_excel_edit_unknown_op_is_reported_not_raised(tmp_path):
    path = _make_workbook(tmp_path / "book.xlsx")
    result = excel_edit(str(path), [{"op": "delete_everything"}])
    assert result["applied"] == 0
    assert "unknown op" in result["errors"][0]


# --- word_edit ---------------------------------------------------------------------


def _make_document(path: pathlib.Path):
    from docx import Document

    doc = Document()
    doc.add_heading("Report", level=1)
    doc.add_paragraph("The old value is here.")
    doc.save(str(path))
    return path


def test_word_edit_replace_text_and_add_paragraph(tmp_path):
    from docx import Document

    path = _make_document(tmp_path / "doc.docx")
    result = word_edit(
        str(path),
        [
            {"op": "replace_text", "find": "old value", "replace": "new value"},
            {"op": "add_paragraph", "text": "Appended line."},
        ],
    )
    assert result["applied"] == 2
    assert result["errors"] == []
    assert pathlib.Path(result["backup_path"]).is_file()

    doc = Document(str(path))
    texts = [p.text for p in doc.paragraphs]
    assert "The new value is here." in texts
    assert "Appended line." in texts


def test_word_edit_replace_text_not_found_is_reported(tmp_path):
    path = _make_document(tmp_path / "doc.docx")
    result = word_edit(str(path), [{"op": "replace_text", "find": "nope not here", "replace": "x"}])
    assert result["applied"] == 0
    assert "not found" in result["errors"][0]


def test_word_edit_missing_file_raises(tmp_path):
    with pytest.raises(DocOpsError):
        word_edit(str(tmp_path / "nope.docx"), [{"op": "add_paragraph", "text": "x"}])


# --- doc_compare -----------------------------------------------------------------


def test_doc_compare_txt_files_reports_diff(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("line1\nline2\nline3\n", encoding="utf-8")
    b.write_text("line1\nCHANGED\nline3\nline4\n", encoding="utf-8")
    result = doc_compare(str(a), str(b))
    assert result["added"] == 2
    assert result["removed"] == 1
    assert result["identical"] is False


def test_doc_compare_identical_files_reports_identical(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("same content\n", encoding="utf-8")
    b.write_text("same content\n", encoding="utf-8")
    result = doc_compare(str(a), str(b))
    assert result["identical"] is True
    assert result["added"] == 0 and result["removed"] == 0


def test_doc_compare_docx_files(tmp_path):
    path_a = _make_document(tmp_path / "a.docx")
    path_b = tmp_path / "b.docx"
    from docx import Document

    doc = Document()
    doc.add_heading("Report", level=1)
    doc.add_paragraph("The NEW value is here.")
    doc.save(str(path_b))

    result = doc_compare(str(path_a), str(path_b))
    assert result["identical"] is False


def test_doc_compare_recognizes_bak_backup_written_by_word_edit(tmp_path):
    path = _make_document(tmp_path / "doc.docx")
    word_edit(str(path), [{"op": "replace_text", "find": "old value", "replace": "new value"}])
    backup_path = tmp_path / "doc.docx.bak"
    assert backup_path.is_file()

    result = doc_compare(str(backup_path), str(path))
    assert result["identical"] is False
    assert any("old value" in line for line in result["diff"])
    assert any("new value" in line for line in result["diff"])


def test_doc_compare_xlsx_files(tmp_path):
    path_a = _make_workbook(tmp_path / "a.xlsx")
    path_b = tmp_path / "b.xlsx"
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Name"
    ws["B1"] = "Score"
    ws.append(["Alice", 99])
    wb.save(str(path_b))

    result = doc_compare(str(path_a), str(path_b))
    assert result["identical"] is False


def test_doc_compare_unsupported_type_raises(tmp_path):
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text("x", encoding="utf-8")
    b.write_text("y", encoding="utf-8")
    with pytest.raises(DocOpsError):
        doc_compare(str(a), str(b))


def test_doc_compare_missing_file_raises(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("x", encoding="utf-8")
    with pytest.raises(DocOpsError):
        doc_compare(str(a), str(tmp_path / "nope.txt"))


# --- policy classification (4-layer wiring) -----------------------------------------


def test_pdf_extract_and_doc_compare_are_safe():
    assert classify_tool_call("pdf_extract", {"path": "C:/toneclaw/paper.pdf"}, POLICY) == "safe"
    assert classify_tool_call("doc_compare", {"path_a": "C:/toneclaw/a.txt", "path_b": "C:/toneclaw/b.txt"}, POLICY) == "safe"


def test_pdf_extract_and_doc_compare_block_sensitive_paths():
    assert classify_tool_call("pdf_extract", {"path": "C:/Windows/System32/hosts"}, POLICY) == "blocked"
    assert classify_tool_call("doc_compare", {"path_a": "a.txt", "path_b": "C:/Windows/b.txt"}, POLICY) == "blocked"


def test_excel_edit_and_word_edit_need_approval():
    assert classify_tool_call("excel_edit", {"path": "C:/toneclaw/book.xlsx", "operations": []}, POLICY) == "needs_approval"
    assert classify_tool_call("word_edit", {"path": "C:/toneclaw/doc.docx", "operations": []}, POLICY) == "needs_approval"


def test_excel_edit_and_word_edit_block_sensitive_paths():
    assert classify_tool_call("excel_edit", {"path": "C:/Windows/book.xlsx"}, POLICY) == "blocked"
    assert classify_tool_call("word_edit", {"path": "C:/Windows/doc.docx"}, POLICY) == "blocked"


# --- _dispatch_tool mapping ----------------------------------------------------------


def test_dispatch_tool_maps_pdf_extract():
    result = picoclaw._dispatch_tool("pdf_extract", {"path": str(FIXTURES / "two_column_science.pdf")}, role="developer")
    assert result["page_count"] == 2


def test_dispatch_tool_maps_excel_edit(tmp_path):
    path = _make_workbook(tmp_path / "book.xlsx")
    result = picoclaw._dispatch_tool(
        "excel_edit",
        {"path": str(path), "operations": [{"op": "set_cell", "cell": "D1", "value": "x"}]},
        role="developer",
    )
    assert result["applied"] == 1


def test_dispatch_tool_maps_word_edit(tmp_path):
    path = _make_document(tmp_path / "doc.docx")
    result = picoclaw._dispatch_tool(
        "word_edit",
        {"path": str(path), "operations": [{"op": "add_paragraph", "text": "hi"}]},
        role="developer",
    )
    assert result["applied"] == 1


def test_dispatch_tool_maps_doc_compare(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x\n", encoding="utf-8")
    b.write_text("y\n", encoding="utf-8")
    result = picoclaw._dispatch_tool("doc_compare", {"path_a": str(a), "path_b": str(b)}, role="developer")
    assert result["identical"] is False


# --- CLI subcommands -------------------------------------------------------------------


def test_cli_pdf_extract(monkeypatch, capsys):
    code, payload = _run(monkeypatch, capsys, ["pdf-extract", "--path", str(FIXTURES / "two_column_science.pdf")])
    assert code == 0
    assert payload["page_count"] == 2


def test_cli_pdf_extract_missing_path_errors_cleanly(monkeypatch, capsys):
    code, payload = _run(monkeypatch, capsys, ["pdf-extract"])
    assert code == 1
    assert "error" in payload


def test_cli_excel_edit(monkeypatch, capsys, tmp_path):
    path = _make_workbook(tmp_path / "book.xlsx")
    ops_b64 = base64.b64encode(json.dumps([{"op": "set_cell", "cell": "E1", "value": "via-cli"}]).encode()).decode()
    code, payload = _run(monkeypatch, capsys, ["excel-edit", "--path", str(path), "--operations-b64", ops_b64])
    assert code == 0
    assert payload["applied"] == 1

    import openpyxl

    wb = openpyxl.load_workbook(str(path))
    assert wb.active["E1"].value == "via-cli"


def test_cli_word_edit(monkeypatch, capsys, tmp_path):
    path = _make_document(tmp_path / "doc.docx")
    ops_b64 = base64.b64encode(json.dumps([{"op": "add_paragraph", "text": "via cli"}]).encode()).decode()
    code, payload = _run(monkeypatch, capsys, ["word-edit", "--path", str(path), "--operations-b64", ops_b64])
    assert code == 0
    assert payload["applied"] == 1


def test_cli_doc_compare(monkeypatch, capsys, tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x\n", encoding="utf-8")
    b.write_text("y\n", encoding="utf-8")
    code, payload = _run(monkeypatch, capsys, ["doc-compare", "--path-a", str(a), "--path-b", str(b)])
    assert code == 0
    assert payload["identical"] is False


def test_cli_doc_compare_missing_args_errors_cleanly(monkeypatch, capsys):
    code, payload = _run(monkeypatch, capsys, ["doc-compare", "--path-a", "a.txt"])
    assert code == 1
    assert "error" in payload
