"""sourceclaw_core.score - trust and relevance scoring (section 9.9).

Rule-based for now, per the plan: "comecar com BM25/regras; classificador so
quando houver dados rotulados pela revisao humana." No labeled data exists yet.
"""
import time

TYPE_BASE_TRUST = {
    "article": 0.9,
    "standard": 0.8,
    "official_doc": 0.75,
    "patent": 0.7,
    "preprint": 0.6,
    "dataset": 0.55,
    "report": 0.5,
    "news": 0.3,
}

OFFICIAL_CONNECTORS = {"crossref", "openalex", "arxiv", "unpaywall", "europepmc", "semanticscholar"}

# Keyword set for the PFAS-MXene-MOF dissertation theme (section 9.9).
PROJECT_KEYWORDS = [
    "pfoa", "pfos", "pfas", "ti3c2tx", "mxene", "uio-66", "uio-66-nh2", "mof",
    "adsorption", "dft", "md", "hydration", "anion", "defect", "hybrid",
]


def trust_score(source: dict) -> float:
    score = TYPE_BASE_TRUST.get(source.get("type"), 0.5)
    if source.get("doi"):
        score += 0.05
    if source.get("venue"):
        score += 0.05
    if (source.get("connector") or "") in OFFICIAL_CONNECTORS:
        score += 0.05
    year = source.get("year")
    if year:
        try:
            age = time.gmtime().tm_year - int(year)
            if age > 15:
                score -= 0.05
        except (TypeError, ValueError):
            pass
    return max(0.0, min(1.0, round(score, 3)))


def relevance_score(source: dict) -> float:
    haystack = f"{source.get('title') or ''} {source.get('abstract') or ''}".lower()
    if not haystack.strip():
        return 0.0
    matches = sum(1 for kw in PROJECT_KEYWORDS if kw in haystack)
    return round(min(1.0, matches / 5), 3)


def run_score_pass(limit: int = 50) -> dict:
    """Advance sources with status='deduped' to 'scored', computing both scores."""
    from . import db, registry

    processed = 0
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        rows = conn.execute(
            "SELECT * FROM sources WHERE status = 'deduped' ORDER BY first_seen_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
        sources = [db.row_to_dict(r, columns) for r in rows]

    for source in sources:
        registry.update_fields(
            source["id"],
            trust_score=trust_score(source),
            relevance_score=relevance_score(source),
        )
        registry.set_status(source["id"], "scored")
        registry.set_status(source["id"], "in_review")
        processed += 1

    return {"processed": processed}
