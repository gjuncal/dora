"""sourceclaw_core.connectors.openalex - OpenAlex works search (no key; polite
pool via mailto param)."""
import json
import urllib.parse

from .. import fetcher

NAME = "openalex"
BASE_URL = "https://api.openalex.org/works"

_TYPE_MAP = {
    "article": "article",
    "preprint": "preprint",
    "book-chapter": "article",
    "report": "report",
    "dataset": "dataset",
}


def _reconstruct_abstract(inverted_index: dict | None) -> str:
    if not inverted_index:
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        for idx in idxs:
            positions.append((idx, word))
    positions.sort(key=lambda p: p[0])
    return " ".join(word for _, word in positions)


def _normalize(item: dict) -> dict:
    doi = (item.get("doi") or "").replace("https://doi.org/", "")
    authors = []
    for authorship in item.get("authorships", []) or []:
        name = (authorship.get("author") or {}).get("display_name", "").strip()
        if name:
            authors.append(name)
    primary_location = item.get("primary_location") or {}
    source = primary_location.get("source") or {}
    return {
        "type": _TYPE_MAP.get(item.get("type", ""), "article"),
        "title": item.get("title") or item.get("display_name") or "",
        "abstract": _reconstruct_abstract(item.get("abstract_inverted_index")),
        "year": item.get("publication_year"),
        "doi": doi,
        "url": item.get("doi") or primary_location.get("landing_page_url") or item.get("id", ""),
        "authors": authors,
        "venue": source.get("display_name", ""),
        "language": item.get("language"),
        "connector": NAME,
    }


def search(query: str, rows: int = 20, contact_email: str | None = None) -> dict:
    params = {"search": query, "per-page": max(1, min(rows, 100))}
    if contact_email:
        params["mailto"] = contact_email
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    response = fetcher.api_get(url)
    if not response.get("ok"):
        return {"error": response.get("error", "OpenAlex request failed"), "connector": NAME}
    try:
        payload = json.loads(response["body"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"error": f"Invalid OpenAlex response: {exc}", "connector": NAME}

    items = payload.get("results") or []
    return {"connector": NAME, "results": [_normalize(item) for item in items]}
