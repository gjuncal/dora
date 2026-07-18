"""sourceclaw_core.extract.html - naive readable-text extraction for static
pages (WP-20). Not a full port of Mozilla's Readability algorithm - strips
script/style/nav/header/footer/aside/form/noscript, prefers <article>/<main>/
role=main if present and substantial, otherwise falls back to the largest
top-level text block. Mirrors extract/pdf.py's pypdf-with-naive-fallback
philosophy rather than adding a heavy readability dependency for what is, for
regulator/newsroom pages, a fairly simple document structure.
"""
import re

_STRIP_TAGS = ("script", "style", "nav", "header", "footer", "aside", "form", "noscript")
_MIN_ARTICLE_CHARS = 200


def _extract_with_lxml(html: str) -> str | None:
    try:
        from lxml import html as lxml_html  # type: ignore
    except ImportError:
        return None

    try:
        tree = lxml_html.fromstring(html)
    except Exception:
        return None

    for tag in _STRIP_TAGS:
        for el in tree.xpath(f"//{tag}"):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)

    for xpath in ("//article", "//main", "//*[@role='main']"):
        for candidate in tree.xpath(xpath):
            text = re.sub(r"\s+", " ", candidate.text_content()).strip()
            if len(text) >= _MIN_ARTICLE_CHARS:
                return text

    best = ""
    for el in tree.xpath("//div | //section | //body"):
        text = re.sub(r"\s+", " ", el.text_content()).strip()
        if len(text) > len(best):
            best = text
    return best or None


def _extract_naive_regex(html: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _title_of(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


def extract_text(html: str) -> dict:
    """Returns {text, title, extractor}. `extractor` is 'lxml' when the DOM-aware
    path produced a substantial result, 'naive' when it fell back to a plain
    tag-strip (missing/broken lxml, or no substantial content found)."""
    text = _extract_with_lxml(html)
    extractor = "lxml"
    if not text or len(text) < _MIN_ARTICLE_CHARS:
        text = _extract_naive_regex(html)
        extractor = "naive"
    return {"text": text, "title": _title_of(html), "extractor": extractor}
