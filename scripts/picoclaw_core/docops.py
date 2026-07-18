"""
WP-12: PDF extraction, spreadsheet/document editing with automatic backup, and
textual diff of two documents.

PDF extraction uses pdfplumber, not pymupdf/fitz - pymupdf's license is AGPL,
which the plan's own WP-12 risk note explicitly flags as a bundling risk for a
distributed app ("avaliar pdfplumber/pdfminer como alternativa permissiva
antes de embutir"); pdfplumber wraps pdfminer.six (MIT-ish permissive) and,
critically, exposes per-word bounding boxes, which is what makes column-aware
extraction (below) possible at all - pymupdf's plain text mode has the exact
same multi-column ordering problem pdfplumber does by default.

`extract_pdf` degrades to a naive regex pull of parenthesized PDF text-show
strings when pdfplumber isn't installed or a given PDF fails to open - the
same fallback shape already used by `sourceclaw_core/extract/pdf.py` (WP-18)
and `minirag.py`'s ingest path, which this module's `extract_pdf` now backs
(see the `pdf_extract` docstring in tool-schemas.json: "WP-12 (dedicated
robust PDF extractor) has not landed yet" is no longer true).

excel_edit/word_edit operate on an EXISTING file (unlike excel_create/
word_create, which always start a fresh workbook/document) via a small set of
declarative operations, and always write a `<path>.bak` sibling copy of the
original before saving - the WP's own acceptance criterion ("original sempre
com backup"). Editing in place (load_workbook/Document on the existing file,
mutate, save) is what preserves formatting of cells/paragraphs the operations
never touch, rather than rebuilding the file from scratch.
"""
from __future__ import annotations

import difflib
import hashlib
import re
import shutil
from pathlib import Path
from typing import Any


class DocOpsError(ValueError):
    """Raised for a missing/unreadable file, an unsupported format, or a
    malformed/unknown declarative operation."""


# --- PDF extraction --------------------------------------------------------------


def _effective_suffix(path: Path) -> str:
    """The extension that actually determines file type, unwrapping a single
    trailing `.bak` (excel_edit/word_edit's own backup suffix) so a backup
    file is still recognized as its underlying type - the most natural
    doc_compare use right after an edit is diffing a file against the
    `<path>.bak` those tools just wrote."""
    suffix = path.suffix.lower()
    if suffix == ".bak":
        return path.with_suffix("").suffix.lower()
    return suffix


def _extract_naive(path: Path) -> str:
    data = path.read_bytes()
    decoded = data.decode("latin-1", errors="ignore")
    strings = re.findall(r"\(([^\)]{20,})\)", decoded)
    if strings:
        return "\n".join(strings)
    return re.sub(r"\s+", " ", decoded)


def _line_clusters(words: list[dict], line_tolerance: float = 3.0) -> list[list[dict]]:
    ordered = sorted(words, key=lambda w: w["top"])
    lines: list[list[dict]] = []
    current: list[dict] = []
    current_top: float | None = None
    for w in ordered:
        top = w["top"]
        if current_top is None or abs(top - current_top) <= line_tolerance:
            current.append(w)
            current_top = top if current_top is None else current_top
        else:
            lines.append(current)
            current = [w]
            current_top = top
    if current:
        lines.append(current)
    return lines


def _line_gap_midpoint(line_words: list[dict], page_width: float, min_gap_ratio: float = 0.04) -> float | None:
    """The largest x-gap between two adjacent words on this one line, if it
    falls within the plausible gutter zone (middle 40% of the page) and is
    wide enough to be a real column gutter rather than ordinary word spacing."""
    if len(line_words) < 2:
        return None
    ordered = sorted(line_words, key=lambda w: w["x0"])
    lo, hi = page_width * 0.3, page_width * 0.7
    best_gap, best_mid = 0.0, None
    for a, b in zip(ordered, ordered[1:]):
        gap = b["x0"] - a["x1"]
        mid = (a["x1"] + b["x0"]) / 2
        if lo <= mid <= hi and gap > best_gap:
            best_gap, best_mid = gap, mid
    if best_mid is not None and best_gap >= page_width * min_gap_ratio:
        return best_mid
    return None


def _find_column_split(words: list[dict], page_width: float) -> float | None:
    """A real two-column layout shows the same vertical gutter on MOST lines of
    body text - a title or other full-width line has no internal gap and
    simply doesn't vote. Requires several lines to agree (median of their
    individual gap midpoints) before trusting a column split, so one noisy
    line can't misfire it; single-column pages naturally have ~zero votes."""
    if not words or page_width <= 0:
        return None
    candidates = [
        gap
        for line in _line_clusters(words)
        for gap in (_line_gap_midpoint(line, page_width),)
        if gap is not None
    ]
    if len(candidates) < 3:
        return None
    candidates.sort()
    return candidates[len(candidates) // 2]


def _words_to_text(words: list[dict], line_tolerance: float = 3.0) -> str:
    if not words:
        return ""
    ordered = sorted(words, key=lambda w: (round(w["top"] / line_tolerance), w["x0"]))
    lines: list[list[dict]] = []
    current: list[dict] = []
    current_top = None
    for w in ordered:
        top = w["top"]
        if current_top is None or abs(top - current_top) <= line_tolerance:
            current.append(w)
            current_top = top if current_top is None else current_top
        else:
            lines.append(current)
            current = [w]
            current_top = top
    if current:
        lines.append(current)
    return "\n".join(" ".join(w["text"] for w in sorted(line, key=lambda w: w["x0"])) for line in lines)


def _extract_page_text(page: Any) -> str:
    """Known, accepted limitation (verified against a real generated 2-column
    fixture, not assumed): a full-width title/byline straddling the column
    gutter gets assigned to whichever side each of its words individually
    falls on, so it comes out split and reordered across the two column
    blocks - only the title/header line, never the body paragraphs, which is
    what `pdf_extract`'s acceptance criterion ("PDF de 2 colunas extrai texto
    legivel por pagina") actually cares about. Fixing header detection too
    would need per-line column-membership classification instead of a single
    global split_x; judged not worth the added complexity for what the WP
    asks for - `confidence`/`warnings` already signal this is heuristic, not
    exact, extraction."""
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
    if not words:
        return page.extract_text() or ""
    split_x = _find_column_split(words, page.width)
    if split_x is None:
        return _words_to_text(words)
    left = [w for w in words if (w["x0"] + w["x1"]) / 2 < split_x]
    right = [w for w in words if (w["x0"] + w["x1"]) / 2 >= split_x]
    if not left or not right:
        return _words_to_text(words)
    return "\n\n".join(t for t in (_words_to_text(left), _words_to_text(right)) if t)


def extract_pdf(path_str: str) -> dict:
    """Text per page + basic metadata + a confidence score + a needs_ocr flag
    for scanned/image-only PDFs with little or no embedded text."""
    path = Path(path_str)
    if not path.exists():
        raise DocOpsError(f"File not found: {path_str}")
    if _effective_suffix(path) != ".pdf":
        raise DocOpsError(f"Not a PDF: {path_str}")

    pages: list[dict] = []
    metadata: dict = {}
    extractor = "naive"

    try:
        import pdfplumber  # type: ignore
    except ImportError:
        pdfplumber = None  # type: ignore

    if pdfplumber is not None:
        try:
            with pdfplumber.open(str(path)) as pdf:
                metadata = {
                    k: v
                    for k, v in (pdf.metadata or {}).items()
                    if k in ("Title", "Author", "Subject", "Producer", "CreationDate") and v
                }
                for i, page in enumerate(pdf.pages, start=1):
                    text = _extract_page_text(page).strip()
                    pages.append({"page": i, "text": text, "char_count": len(text)})
            if pages:
                extractor = "pdfplumber"
        except Exception:
            pages = []

    if not pages:
        naive_text = _extract_naive(path)
        pages = [{"page": 1, "text": naive_text, "char_count": len(naive_text)}] if naive_text.strip() else []
        extractor = "naive"

    total_chars = sum(p["char_count"] for p in pages)
    size = path.stat().st_size
    density = total_chars / max(1, size)
    confidence = 0.9 if extractor == "pdfplumber" and total_chars > 0 else (0.4 if total_chars > 0 else 0.0)
    low_text_pages = sum(1 for p in pages if p["char_count"] < 20)
    needs_ocr = bool(pages) and (low_text_pages / len(pages)) > 0.5

    warnings: list[str] = []
    if extractor == "naive":
        warnings.append("pdfplumber unavailable or failed to open this file; used naive text extraction")
    if needs_ocr:
        warnings.append("most pages have little/no extractable text; PDF may need OCR")
    if not pages:
        warnings.append("no extractable text found")

    return {
        "path": str(path),
        "pages": pages,
        "page_count": len(pages),
        "metadata": metadata,
        "extractor": extractor,
        "confidence": confidence,
        "density": density,
        "needs_ocr": needs_ocr,
        "warnings": warnings,
        "content_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


# --- backup helper (shared by excel_edit/word_edit) -------------------------------


def _backup(path: Path) -> str:
    backup_path = path.with_name(path.name + ".bak")
    shutil.copy2(path, backup_path)
    return str(backup_path)


# --- spreadsheet editing -----------------------------------------------------------


def excel_edit(path_str: str, operations: list[dict]) -> dict:
    path = Path(path_str)
    if not path.exists():
        raise DocOpsError(f"File not found: {path_str}")
    if not operations:
        raise DocOpsError("operations must be a non-empty list")
    try:
        import openpyxl  # type: ignore
    except ImportError:
        raise DocOpsError("openpyxl not available - rebuild sidecar with openpyxl installed")

    backup_path = _backup(path)
    workbook = openpyxl.load_workbook(str(path))
    applied = 0
    errors: list[str] = []

    for i, op in enumerate(operations):
        try:
            kind = op.get("op")
            sheet_name = op.get("sheet")
            sheet = workbook[sheet_name] if sheet_name else workbook.active
            if kind == "set_cell":
                sheet[str(op["cell"])] = op.get("value")
            elif kind == "add_row":
                sheet.append(op.get("values", []))
            elif kind == "replace_text":
                find = str(op["find"])
                replace = str(op["replace"])
                for row in sheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str) and find in cell.value:
                            cell.value = cell.value.replace(find, replace)
            else:
                errors.append(f"operation {i}: unknown op {kind!r}")
                continue
            applied += 1
        except Exception as exc:
            errors.append(f"operation {i}: {exc}")

    workbook.save(str(path))
    return {"path": str(path), "backup_path": backup_path, "applied": applied, "errors": errors}


# --- word document editing ----------------------------------------------------------


def _replace_in_paragraph(paragraph: Any, find: str, replace: str) -> bool:
    """python-docx frequently splits a paragraph's text across several `run`
    objects at formatting boundaries, so a naive per-run substring replace can
    silently miss a match that spans two runs. Rebuild the whole paragraph's
    text on the first run and blank the rest when (and only when) `find`
    actually appears in the concatenated text - a paragraph with no match is
    left completely untouched, including its run structure."""
    full_text = "".join(r.text for r in paragraph.runs)
    if find not in full_text:
        return False
    new_text = full_text.replace(find, replace)
    if paragraph.runs:
        paragraph.runs[0].text = new_text
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.text = new_text
    return True


def word_edit(path_str: str, operations: list[dict]) -> dict:
    path = Path(path_str)
    if not path.exists():
        raise DocOpsError(f"File not found: {path_str}")
    if not operations:
        raise DocOpsError("operations must be a non-empty list")
    try:
        from docx import Document  # type: ignore
    except ImportError:
        raise DocOpsError("python-docx not available - rebuild sidecar with python-docx installed")

    backup_path = _backup(path)
    doc = Document(str(path))
    applied = 0
    errors: list[str] = []

    for i, op in enumerate(operations):
        try:
            kind = op.get("op")
            if kind == "replace_text":
                find = str(op["find"])
                replace = str(op["replace"])
                matched = False
                for para in doc.paragraphs:
                    if _replace_in_paragraph(para, find, replace):
                        matched = True
                if not matched:
                    errors.append(f"operation {i}: '{find}' not found in document")
                    continue
            elif kind == "add_paragraph":
                doc.add_paragraph(str(op.get("text", "")), style=op.get("style"))
            else:
                errors.append(f"operation {i}: unknown op {kind!r}")
                continue
            applied += 1
        except Exception as exc:
            errors.append(f"operation {i}: {exc}")

    doc.save(str(path))
    return {"path": str(path), "backup_path": backup_path, "applied": applied, "errors": errors}


# --- document comparison -------------------------------------------------------------


def _document_text(path: Path) -> str:
    if not path.exists():
        raise DocOpsError(f"File not found: {path}")
    suffix = _effective_suffix(path)
    if suffix == ".pdf":
        result = extract_pdf(str(path))
        return "\n\n".join(p["text"] for p in result["pages"])
    if suffix == ".docx":
        try:
            from docx import Document  # type: ignore
        except ImportError:
            raise DocOpsError("python-docx not available - rebuild sidecar with python-docx installed")
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    if suffix == ".xlsx":
        try:
            import openpyxl  # type: ignore
        except ImportError:
            raise DocOpsError("openpyxl not available - rebuild sidecar with openpyxl installed")
        workbook = openpyxl.load_workbook(str(path), data_only=True)
        lines = []
        for sheet in workbook.worksheets:
            lines.append(f"# {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                lines.append("\t".join("" if v is None else str(v) for v in row))
        return "\n".join(lines)
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")
    raise DocOpsError(f"Unsupported file type for comparison: {suffix}")


def doc_compare(path_a_str: str, path_b_str: str) -> dict:
    text_a = _document_text(Path(path_a_str))
    text_b = _document_text(Path(path_b_str))
    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()
    diff = list(
        difflib.unified_diff(lines_a, lines_b, fromfile=path_a_str, tofile=path_b_str, lineterm="")
    )
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return {
        "path_a": path_a_str,
        "path_b": path_b_str,
        "diff": diff,
        "added": added,
        "removed": removed,
        "identical": added == 0 and removed == 0,
    }
