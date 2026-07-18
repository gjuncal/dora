"""sourceclaw_core.connectors.unpaywall - locate a legal open-access PDF for a DOI.

Unpaywall requires an `email` query param identifying the caller (their polite-use
policy, not optional like Crossref's mailto) — without one this returns an error
instead of guessing or omitting it silently.
"""
import json
import urllib.parse

from .. import fetcher

NAME = "unpaywall"
BASE_URL = "https://api.unpaywall.org/v2"


def lookup(doi: str, contact_email: str) -> dict:
    doi = (doi or "").strip()
    if not doi:
        return {"error": "Missing DOI", "connector": NAME}
    if not contact_email:
        return {"error": "Unpaywall requires a contact email (SOURCECLAW_CONTACT_EMAIL)", "connector": NAME}

    url = f"{BASE_URL}/{urllib.parse.quote(doi)}?{urllib.parse.urlencode({'email': contact_email})}"
    response = fetcher.api_get(url)
    if not response.get("ok"):
        return {"error": response.get("error", "Unpaywall request failed"), "connector": NAME}

    try:
        payload = json.loads(response["body"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"error": f"Invalid Unpaywall response: {exc}", "connector": NAME}

    best = payload.get("best_oa_location") or {}
    return {
        "connector": NAME,
        "doi": payload.get("doi", doi),
        "is_oa": bool(payload.get("is_oa")),
        "pdf_url": best.get("url_for_pdf") or None,
        "landing_url": best.get("url") or None,
        "license": best.get("license"),
        "host_type": best.get("host_type"),
    }
