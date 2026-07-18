"""sourceclaw_core.connectors.generic_http - fetch + readability-extract a
single static page (WP-20 step 2: allowlisted regulator/journal pages without
RSS, and enrichment of RSS item links with full article text). Reuses
`fetcher.fetch()` in full (SSRF guard, robots.txt, per-domain rate limit, ETag
disk cache) rather than duplicating any of it - this module is connector-layer
glue only, same division of responsibility as every other sourceclaw connector.
"""
import hashlib
import re

from .. import fetcher
from ..extract import html as html_extract

NAME = "generic_http"

_CHARSET_HEADER_RE = re.compile(r"charset=([\w\-]+)", re.IGNORECASE)
_CHARSET_META_RE = re.compile(r'<meta[^>]+charset=["\']?([\w\-]+)', re.IGNORECASE)


def _detect_charset(raw: bytes, content_type: str) -> str:
    """Government/legacy regulator pages frequently serve ISO-8859-1/Windows-1252
    without (or with a misleading) charset header - blindly decoding every page
    as UTF-8 silently mangles accented text into mojibake (caught live against
    a real ANVISA RSS item during this WP's manual validation, not a fixture)."""
    header_match = _CHARSET_HEADER_RE.search(content_type or "")
    if header_match:
        return header_match.group(1)
    head_text = raw[:4096].decode("ascii", errors="ignore")
    meta_match = _CHARSET_META_RE.search(head_text)
    if meta_match:
        return meta_match.group(1)
    return "utf-8"


def _decode_html(raw: bytes, content_type: str) -> str:
    charset = _detect_charset(raw, content_type)
    try:
        return raw.decode(charset, errors="strict")
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", errors="replace")


def fetch_page(url: str) -> dict:
    result = fetcher.fetch(url, use_cache=True, respect_robots=True)
    if not result.get("ok"):
        return {
            "error": result.get("error", "page fetch failed"),
            "blocked_reason": result.get("blocked_reason"),
            "connector": NAME,
        }

    content = result["content"]
    content_type = result.get("content_type", "")
    extracted = html_extract.extract_text(_decode_html(content, content_type))
    return {
        "connector": NAME,
        "url": url,
        "title": extracted["title"],
        "text": extracted["text"],
        "extractor": extracted["extractor"],
        "raw_html": content,
        "content_sha256": hashlib.sha256(content).hexdigest(),
        "content_type": content_type,
    }
