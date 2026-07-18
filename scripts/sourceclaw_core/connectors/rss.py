"""sourceclaw_core.connectors.rss - RSS 1.0/2.0 / Atom feed parsing (WP-20).

Tries a minimal stdlib `xml.etree.ElementTree` parser FIRST, falling back to
`feedparser` (when installed) only if the stdlib parse finds zero items. This
is the reverse of the naive-fallback pattern `extract/pdf.py` uses for
`pypdf` - deliberately, based on a real finding during this WP's manual
validation: `feedparser` mis-decoded a real, well-formed RSS 1.0/RDF feed
(ANVISA's, one of the seed feeds in `agent/sources/feeds.yaml`) into mojibake
even though its own `encoding` field correctly reported "utf-8" and the raw
bytes decode as valid UTF-8 on their own - a feedparser-internal bug on this
feed dialect, not a code path issue on our side (confirmed by decoding the
exact same bytes independently). `ElementTree` decodes the same bytes
correctly (Python's XML decoding respects the declared encoding and is not
prone to the same bug), so for any XML that stdlib can parse at all, stdlib
now wins; feedparser's tolerance for genuinely malformed/HTML-ish feeds is
kept as the fallback for cases stdlib can't handle at all.

The stdlib parser matches `<item>`/`<entry>` by LOCAL tag name (ignoring
namespace), which is what makes it handle RSS 2.0 (unnamespaced), RSS 1.0/RDF
(everything namespaced under purl.org/rss/1.0/), and Atom (entry/title/
summary/link[href]) with one unified pass instead of three separate branches.

Fetching itself is not this module's job - it reuses `fetcher.fetch()` in
full (SSRF guard, robots.txt, per-domain rate limit, ETag cache), same as
every other content fetch in sourceclaw.
"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .. import fetcher

NAME = "rss"


def _strip_tags(text: str | None) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


def _normalize_date(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).timestamp()
    except (TypeError, ValueError):
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(raw, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    return None


def _parse_with_feedparser(body: bytes) -> list[dict] | None:
    try:
        import feedparser  # type: ignore
    except ImportError:
        return None

    parsed = feedparser.parse(body)
    items = []
    for entry in parsed.entries:
        link = (entry.get("link") or "").strip()
        published = entry.get("published") or entry.get("updated")
        items.append(
            {
                "title": (entry.get("title") or "").strip(),
                "url": link,
                "summary": _strip_tags(entry.get("summary")),
                "published_at": _normalize_date(published),
                "guid": (entry.get("id") or link).strip(),
            }
        )
    return items


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(el: ET.Element, name: str) -> str:
    """Text content of the first direct child matching `name` by local tag
    name, or its `href` attribute (Atom's `<link href="..."/>` is empty)."""
    for child in el:
        if _local_tag(child.tag) != name:
            continue
        if child.text and child.text.strip():
            return child.text.strip()
        href = child.get("href")
        if href:
            return href.strip()
    return ""


def _parse_naive(body: bytes) -> list[dict]:
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return []

    items = []
    for el in root.iter():
        local = _local_tag(el.tag)
        if local not in ("item", "entry"):
            continue
        link = _child_text(el, "link")
        title = _child_text(el, "title")
        description = _child_text(el, "description") or _child_text(el, "summary")
        # "date" catches Dublin Core's <dc:date> (local-name match strips the
        # dc: prefix) - RSS 1.0/RDF feeds (e.g. ANVISA's, a shipped seed feed)
        # use dc:date instead of RSS 2.0's pubDate.
        published = (
            _child_text(el, "pubDate")
            or _child_text(el, "updated")
            or _child_text(el, "published")
            or _child_text(el, "date")
        )
        guid = _child_text(el, "guid") or _child_text(el, "id") or link
        items.append(
            {
                "title": title,
                "url": link,
                "summary": _strip_tags(description),
                "published_at": _normalize_date(published),
                "guid": guid,
            }
        )
    return items


def parse(body: bytes) -> list[dict]:
    items = _parse_naive(body)
    if items:
        return items
    return _parse_with_feedparser(body) or []


def fetch_and_parse(feed_url: str) -> dict:
    result = fetcher.fetch(feed_url, use_cache=True, respect_robots=True)
    if not result.get("ok"):
        return {
            "error": result.get("error", "feed fetch failed"),
            "blocked_reason": result.get("blocked_reason"),
            "connector": NAME,
        }
    return {"connector": NAME, "items": parse(result["content"])}
