"""sourceclaw_core.connectors.crossref - Crossref REST API (no key; polite pool
with a contact email in the User-Agent/mailto param)."""
import json
import re
import urllib.parse

from .. import fetcher

NAME = "crossref"
BASE_URL = "https://api.crossref.org/works"

_TYPE_MAP = {
    "journal-article": "article",
    "proceedings-article": "article",
    "book-chapter": "article",
    "posted-content": "preprint",
}


def _strip_jats(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


def _year_from(message: dict) -> int | None:
    for key in ("published-print", "published-online", "published", "issued", "created"):
        parts = (message.get(key) or {}).get("date-parts")
        if parts and parts[0]:
            return parts[0][0]
    return None


def _normalize(message: dict) -> dict:
    titles = message.get("title") or []
    authors = []
    for author in message.get("author", []) or []:
        family = (author.get("family") or "").strip()
        given = (author.get("given") or "").strip()
        if not family and not given:
            continue
        authors.append(f"{family}, {given}" if given else family)
    container = message.get("container-title") or []
    cr_type = str(message.get("type", ""))
    return {
        "type": _TYPE_MAP.get(cr_type, "article" if cr_type else "article"),
        "title": titles[0] if titles else "",
        "abstract": _strip_jats(message.get("abstract", "")),
        "year": _year_from(message),
        "doi": message.get("DOI", ""),
        "url": message.get("URL") or (f"https://doi.org/{message['DOI']}" if message.get("DOI") else ""),
        "authors": authors,
        "venue": container[0] if container else "",
        "language": message.get("language"),
        "connector": NAME,
    }


def search(query: str, rows: int = 20, contact_email: str | None = None) -> dict:
    params = {"query": query, "rows": max(1, min(rows, 100))}
    if contact_email:
        params["mailto"] = contact_email
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    response = fetcher.api_get(url)
    if not response.get("ok"):
        return {"error": response.get("error", "Crossref request failed"), "connector": NAME}
    try:
        payload = json.loads(response["body"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"error": f"Invalid Crossref response: {exc}", "connector": NAME}

    items = (payload.get("message") or {}).get("items") or []
    return {"connector": NAME, "results": [_normalize(item) for item in items]}
