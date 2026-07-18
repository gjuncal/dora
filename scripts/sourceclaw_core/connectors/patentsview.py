"""sourceclaw_core.connectors.patentsview - PatentsView Search API v1 (USPTO
granted patents), section 9.3/WP-19 of the mestrado plan.

Terms of use (documented here per the WP-19 risk note, not just in a README):
data is public domain (USPTO), but PatentsView requires a free API key and rate
limits requests per key (documented ~45 req/min) - `fetcher.api_get`'s shared
per-domain throttle (default 1 req/s, `SOURCECLAW_RATE_LIMIT_SECONDS`) already
keeps us well under that, so no extra per-connector limiter is needed here. See
https://patentsview.org/apis/purpose (terms) and https://search.patentsview.org
(API docs) - request a key there, never hardcode one.

Google Patents is deliberately NOT scraped by this connector (WP-19 step 5):
the `url`/`url_canonical` fields below only build a Google Patents deep link as
a convenience for the human reviewer to click in the UI - sourceclaw's fetcher
never fetches that URL, since patent metadata here comes complete from the
search API itself (no PDF fetch/extract stage needed, see sourceclaw.py's
`cmd_patents_search`).

Known gap, left honest rather than guessed: the Search API v1 `/patent/`
resource (queried here) does not expose full claims text as far as documented;
`_normalize` reads an optional `patent_firstclaim` field defensively (some
PatentsView datasets have carried a first-claim field under that name) and
folds it into the abstract when present, but never assumes it exists. Getting
real claims text would need a separate, currently out-of-scope endpoint/tier -
this connector was never validated against a live API key (see the codebase
retro's WP-19 note), so treat the exact response-shape assumptions below as
best-effort until confirmed against a real key.
"""
import json
import os
import urllib.parse

from .. import fetcher

NAME = "patentsview"
BASE_URL = "https://search.patentsview.org/api/v1/patent/"

FIELDS = [
    "patent_id",
    "patent_title",
    "patent_abstract",
    "patent_date",
    "patent_type",
    "patent_firstclaim",
    "assignees.assignee_organization",
    "inventors.inventor_name_last",
    "inventors.inventor_name_first",
    "cpc_current.cpc_group_id",
]


def _year_from_date(patent_date: str | None) -> int | None:
    if not patent_date or len(patent_date) < 4:
        return None
    try:
        return int(patent_date[:4])
    except ValueError:
        return None


def _assignee_of(record: dict) -> str:
    assignees = record.get("assignees") or []
    for a in assignees:
        org = (a or {}).get("assignee_organization")
        if org:
            return org
    return ""


def _inventors_of(record: dict) -> list[str]:
    authors = []
    for inv in record.get("inventors") or []:
        last = ((inv or {}).get("inventor_name_last") or "").strip()
        first = ((inv or {}).get("inventor_name_first") or "").strip()
        if not last and not first:
            continue
        authors.append(f"{last}, {first}" if first else last)
    return authors


def _normalize(record: dict) -> dict:
    raw_id = str(record.get("patent_id") or "").strip()
    # PatentsView's /patent/ resource is USPTO-granted patents only - "US" is a
    # safe prefix for `db.normalize_patent_family` (WP-21) to key dedup on.
    patent_id = f"US{raw_id}" if raw_id else ""
    abstract = (record.get("patent_abstract") or "").strip()
    first_claim = (record.get("patent_firstclaim") or "").strip()
    if first_claim:
        abstract = f"{abstract}\n\nFirst claim: {first_claim}".strip()

    google_patents_url = f"https://patents.google.com/patent/US{raw_id}" if raw_id else ""

    return {
        "type": "patent",
        "title": record.get("patent_title") or "",
        "abstract": abstract,
        "year": _year_from_date(record.get("patent_date")),
        "doi": "",
        "patent_id": patent_id,
        "url": google_patents_url,
        "url_canonical": google_patents_url,
        "authors": _inventors_of(record),
        "venue": _assignee_of(record),
        "license_note": "PatentsView (USPTO) - public data, see https://patentsview.org/apis/purpose",
        "connector": NAME,
    }


def search(
    query: str,
    rows: int = 20,
    cpc: str | None = None,
    api_key: str | None = None,
) -> dict:
    api_key = api_key or os.environ.get("SOURCECLAW_PATENTSVIEW_API_KEY", "")
    if not api_key:
        return {"error": "PatentsView requires an API key (SOURCECLAW_PATENTSVIEW_API_KEY)", "connector": NAME}
    if not query.strip():
        return {"error": "Missing query", "connector": NAME}

    text_match = {
        "_or": [
            {"_text_any": {"patent_title": query}},
            {"_text_any": {"patent_abstract": query}},
        ]
    }
    q = {"_and": [text_match, {"_begins": {"cpc_current.cpc_group_id": cpc}}]} if cpc else text_match
    o = {"size": max(1, min(rows, 100))}

    params = {"q": json.dumps(q), "f": json.dumps(FIELDS), "o": json.dumps(o)}
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    response = fetcher.api_get(url, headers={"X-Api-Key": api_key})
    if not response.get("ok"):
        return {"error": response.get("error", "PatentsView request failed"), "connector": NAME}

    try:
        payload = json.loads(response["body"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"error": f"Invalid PatentsView response: {exc}", "connector": NAME}

    if payload.get("error"):
        return {"error": payload.get("error") or "PatentsView reported an error", "connector": NAME}

    patents = payload.get("patents") or []
    return {"connector": NAME, "results": [_normalize(p) for p in patents]}
