"""sourceclaw_core.extract.pdf - PDF text extraction.

WP-12 (dedicated robust PDF extractor) has not landed yet, so this mirrors the
pypdf-with-naive-fallback approach already used by minirag.py (WP-16): try
pypdf per page, and if it's unavailable or yields nothing, fall back to a naive
regex pull of parenthesized PDF text-show strings. Swap for WP-12's extractor
once it exists.
"""
import hashlib
import re
from pathlib import Path


def _extract_naive(path: Path) -> str:
    data = path.read_bytes()
    decoded = data.decode("latin-1", errors="ignore")
    strings = re.findall(r"\(([^\)]{20,})\)", decoded)
    if strings:
        return "\n".join(strings)
    return re.sub(r"\s+", " ", decoded)


def extract_pages(path: Path) -> tuple[list[str], str]:
    """Returns (pages_of_text, extractor_name)."""
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        pages = [p for p in pages if p]
        if pages:
            return pages, "pypdf"
    except Exception:
        pass

    naive = _extract_naive(path)
    return ([naive] if naive.strip() else []), "naive"


def fingerprint_pages(pages: list[str], n_pages: int = 2) -> str | None:
    """Content fingerprint over the first `n_pages` of extracted text, whitespace-
    collapsed and lowercased so re-flowed/re-scanned copies of the same PDF still
    match (WP-21 identity cascade step: pdf_fingerprint)."""
    text = " ".join(pages[:n_pages])
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    if not normalized:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def extract_text(path: Path) -> dict:
    """High-level entry point used by the sourceclaw pipeline: returns text,
    page count, extractor used, and a confidence score derived from text density."""
    pages, extractor = extract_pages(path)
    text = "\n\n".join(pages)
    density = len(text) / max(1, path.stat().st_size)
    confidence = 0.9 if extractor == "pypdf" and text.strip() else (0.4 if text.strip() else 0.0)
    warnings = []
    if extractor == "naive":
        warnings.append("pypdf unavailable or failed; used naive text extraction")
    if not text.strip():
        warnings.append("no extractable text; PDF may need OCR")
    return {
        "text": text,
        "pages": len(pages),
        "extractor": extractor,
        "confidence": confidence,
        "density": density,
        "warnings": warnings,
        "content_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "pdf_fingerprint": fingerprint_pages(pages),
    }
