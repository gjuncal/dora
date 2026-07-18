"""sourceclaw_core.connectors.arxiv - arXiv API (Atom feed, no key)."""
import urllib.parse
import xml.etree.ElementTree as ET

from .. import fetcher

NAME = "arxiv"
BASE_URL = "http://export.arxiv.org/api/query"

_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def _text(entry: ET.Element, tag: str) -> str:
    node = entry.find(f"{_ATOM_NS}{tag}")
    return (node.text or "").strip() if node is not None and node.text else ""


def _normalize(entry: ET.Element) -> dict:
    authors = []
    for author in entry.findall(f"{_ATOM_NS}author"):
        name = author.find(f"{_ATOM_NS}name")
        if name is not None and name.text:
            authors.append(name.text.strip())

    doi_node = entry.find(f"{_ARXIV_NS}doi")
    doi = (doi_node.text or "").strip() if doi_node is not None and doi_node.text else ""

    url = ""
    pdf_url = ""
    for link in entry.findall(f"{_ATOM_NS}link"):
        if link.get("title") == "pdf" or link.get("type") == "application/pdf":
            pdf_url = link.get("href", "")
        elif link.get("rel") == "alternate" or link.get("type") == "text/html":
            url = link.get("href", "")
    if not url:
        url = _text(entry, "id")

    published = _text(entry, "published")
    year = int(published[:4]) if published[:4].isdigit() else None

    return {
        "type": "preprint",
        "title": " ".join(_text(entry, "title").split()),
        "abstract": " ".join(_text(entry, "summary").split()),
        "year": year,
        "doi": doi,
        "url": url,
        # arXiv itself is the OA host — no Unpaywall hop needed to find a legal PDF.
        "pdf_url": pdf_url,
        "authors": authors,
        "venue": "arXiv",
        "language": None,
        "connector": NAME,
    }


def search(query: str, rows: int = 20) -> dict:
    params = {"search_query": f"all:{query}", "max_results": max(1, min(rows, 100))}
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    response = fetcher.api_get(url)
    if not response.get("ok"):
        return {"error": response.get("error", "arXiv request failed"), "connector": NAME}

    try:
        root = ET.fromstring(response["body"])
    except ET.ParseError as exc:
        return {"error": f"Invalid arXiv Atom response: {exc}", "connector": NAME}

    entries = root.findall(f"{_ATOM_NS}entry")
    return {"connector": NAME, "results": [_normalize(entry) for entry in entries]}
