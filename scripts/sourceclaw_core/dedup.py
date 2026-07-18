"""sourceclaw_core.dedup - full identity cascade and versioned-handoff support (WP-21).

DOI/title identity is already collapsed at insert time by registry.upsert_source
(WP-18) - except when two candidates share title/author/year but carry two
*different* non-empty DOIs, which registry.py now leaves as distinct rows on
purpose (see find_preprint_published_link below). This module runs the
post-extraction pass: once a source has extracted text (and therefore a
content_sha256 / pdf_fingerprint), look for other sources that are the same
work discovered independently, and record the relationship in `duplicates`
rather than deleting anything.

Cascade order (section 9.8 + WP-21 step 1), first match wins:
  1. DOI normalized (collapsed at insert time already; kept here for symmetry)
  2. patent family
  3. title_norm + first author family + year (skipped when both sides carry a
     different DOI - that case belongs to find_preprint_published_link instead)
  4. content_sha256 (byte-identical fetch from two different URLs)
  5. pdf_fingerprint (first pages of extracted text - catches re-hosted/re-
     scanned copies that aren't byte-identical)
  6. near-dup by Jaccard >= 0.9 over title+abstract word shingles

Methods 1-5 are exact identity: the later-discovered source is marked
'superseded' automatically. Method 6 (near-dup) is a *suggestion only* - per
the WP-21 risk note, generic titles produce false positives, so it is recorded
in `duplicates` and the source proceeds to 'deduped' normally; a human decides
via `sourceclaw dedup report` plus the normal review flow. Nothing is ever
fused - only two distinct rows linked by a `duplicates` row.
"""
import json
import re
import time
import uuid

from . import db

NEAR_DUP_THRESHOLD = 0.9
_ARXIV_DOI_PREFIX = "10.48550/arxiv."


def _now() -> float:
    return time.time()


def is_preprint_doi(doi: str) -> bool:
    return str(doi or "").strip().lower().startswith(_ARXIV_DOI_PREFIX)


def _shingles(text: str, k: int = 3) -> set:
    words = db.normalize_title(text).split()
    if not words:
        return set()
    if len(words) < k:
        return {" ".join(words)}
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def _find_by_doi(conn, source: dict) -> dict | None:
    doi = source.get("doi")
    if not doi:
        return None
    row = conn.execute(
        "SELECT id FROM sources WHERE doi = ? AND id != ? AND first_seen_at < ? "
        "AND status NOT IN ('rejected', 'superseded') ORDER BY first_seen_at ASC LIMIT 1",
        (doi, source["id"], source["first_seen_at"]),
    ).fetchone()
    return {"canonical_id": row[0], "method": "doi", "similarity": 1.0} if row else None


def _find_by_patent_family(conn, source: dict) -> dict | None:
    patent_id = source.get("patent_id")
    if not patent_id:
        return None
    family = db.normalize_patent_family(patent_id)
    if not family:
        return None
    rows = conn.execute(
        "SELECT id, patent_id FROM sources WHERE patent_id IS NOT NULL AND patent_id != '' "
        "AND id != ? AND first_seen_at < ? AND status NOT IN ('rejected', 'superseded') "
        "ORDER BY first_seen_at ASC",
        (source["id"], source["first_seen_at"]),
    ).fetchall()
    for row_id, other_patent in rows:
        if db.normalize_patent_family(other_patent) == family:
            return {"canonical_id": row_id, "method": "patent_family", "similarity": 1.0}
    return None


def _find_by_title_authors_year(conn, source: dict) -> dict | None:
    title_norm = source.get("title_norm")
    if not title_norm:
        return None
    own_doi = source.get("doi") or ""
    rows = conn.execute(
        "SELECT id, authors_json, doi FROM sources WHERE title_norm = ? AND id != ? "
        "AND first_seen_at < ? AND (year IS ? OR year = ?) "
        "AND status NOT IN ('rejected', 'superseded') ORDER BY first_seen_at ASC",
        (title_norm, source["id"], source["first_seen_at"], source.get("year"), source.get("year")),
    ).fetchall()
    if not rows:
        return None
    own_authors = json.loads(source.get("authors_json") or "[]")
    own_family = db.first_author_family(own_authors)
    for row_id, authors_json, other_doi in rows:
        other_doi = other_doi or ""
        if own_doi and other_doi and own_doi != other_doi:
            # Two different DOIs sharing a title/author/year - either a
            # preprint/published pair (handled separately) or a genuine
            # collision; either way it is not a safe auto-supersede here.
            continue
        other_authors = json.loads(authors_json or "[]")
        other_family = db.first_author_family(other_authors)
        if not own_family or not other_family or own_family == other_family:
            return {"canonical_id": row_id, "method": "title_authors_year", "similarity": 0.95}
    return None


def _find_by_content_sha256(conn, source: dict) -> dict | None:
    content_sha256 = source.get("content_sha256")
    if not content_sha256:
        return None
    row = conn.execute(
        "SELECT id FROM sources WHERE content_sha256 = ? AND id != ? AND first_seen_at < ? "
        "AND status NOT IN ('rejected', 'superseded') ORDER BY first_seen_at ASC LIMIT 1",
        (content_sha256, source["id"], source["first_seen_at"]),
    ).fetchone()
    return {"canonical_id": row[0], "method": "content_hash", "similarity": 1.0} if row else None


def _find_by_pdf_fingerprint(conn, source: dict) -> dict | None:
    fingerprint = source.get("pdf_fingerprint")
    if not fingerprint:
        return None
    row = conn.execute(
        "SELECT id FROM sources WHERE pdf_fingerprint = ? AND id != ? AND first_seen_at < ? "
        "AND status NOT IN ('rejected', 'superseded') ORDER BY first_seen_at ASC LIMIT 1",
        (fingerprint, source["id"], source["first_seen_at"]),
    ).fetchone()
    return {"canonical_id": row[0], "method": "pdf_fingerprint", "similarity": 1.0} if row else None


def _find_by_near_dup_shingles(conn, source: dict) -> dict | None:
    own_text = f"{source.get('title') or ''} {source.get('abstract') or ''}".strip()
    own_shingles = _shingles(own_text)
    if not own_shingles:
        return None
    rows = conn.execute(
        "SELECT id, title, abstract FROM sources WHERE id != ? AND first_seen_at < ? "
        "AND status NOT IN ('rejected', 'superseded')",
        (source["id"], source["first_seen_at"]),
    ).fetchall()
    best_id, best_sim = None, 0.0
    for row_id, title, abstract in rows:
        other_text = f"{title or ''} {abstract or ''}".strip()
        sim = _jaccard(own_shingles, _shingles(other_text))
        if sim >= NEAR_DUP_THRESHOLD and sim > best_sim:
            best_id, best_sim = row_id, sim
    if best_id is None:
        return None
    return {"canonical_id": best_id, "method": "near_dup_shingles", "similarity": best_sim}


# Exact-identity methods: safe to auto-supersede the later-discovered source.
_EXACT_METHODS = {"doi", "patent_family", "title_authors_year", "content_hash", "pdf_fingerprint"}

_CASCADE = [
    _find_by_doi,
    _find_by_patent_family,
    _find_by_title_authors_year,
    _find_by_content_sha256,
    _find_by_pdf_fingerprint,
    _find_by_near_dup_shingles,
]


def find_duplicate_of(conn, source: dict) -> dict | None:
    """Run the full identity cascade (section 9.8 / WP-21 step 1) against `source`.
    Only candidates strictly earlier than `source` count, so the earliest record of
    a duplicate cluster is always the one left as canonical. Returns a dict with
    `method` in _EXACT_METHODS (auto-supersede) or 'near_dup_shingles' (suggestion
    only - see module docstring), or None if nothing matches."""
    for finder in _CASCADE:
        hit = finder(conn, source)
        if hit is not None:
            return hit
    return None


def find_preprint_published_link(conn, source: dict) -> dict | None:
    """Detect a same-work preprint<->published pair: matching title+author+year but
    a differing DOI where exactly one side is an arXiv DOI. Independent of
    discovery order - always returns the arXiv side as the preprint to supersede
    and the other as the published canonical (WP-21 step 2: linked, never fused)."""
    title_norm = source.get("title_norm")
    if not title_norm:
        return None
    own_doi = source.get("doi") or ""
    rows = conn.execute(
        "SELECT id, doi, authors_json FROM sources WHERE title_norm = ? AND id != ? "
        "AND (year IS ? OR year = ?) AND status NOT IN ('rejected', 'superseded')",
        (title_norm, source["id"], source.get("year"), source.get("year")),
    ).fetchall()
    if not rows:
        return None
    own_authors = json.loads(source.get("authors_json") or "[]")
    own_family = db.first_author_family(own_authors)
    for other_id, other_doi, other_authors_json in rows:
        other_doi = other_doi or ""
        if not own_doi or not other_doi or own_doi == other_doi:
            continue
        if is_preprint_doi(own_doi) == is_preprint_doi(other_doi):
            continue  # both arXiv or both non-arXiv: not a preprint/published pair
        other_authors = json.loads(other_authors_json or "[]")
        other_family = db.first_author_family(other_authors)
        if own_family and other_family and own_family != other_family:
            continue
        if is_preprint_doi(own_doi):
            return {"preprint_id": source["id"], "published_id": other_id}
        return {"preprint_id": other_id, "published_id": source["id"]}
    return None


def record_duplicate(canonical_id: str, duplicate_id: str, method: str, similarity: float) -> dict:
    with db.connect() as conn:
        existing = conn.execute(
            "SELECT id FROM duplicates WHERE canonical_id = ? AND duplicate_id = ?",
            (canonical_id, duplicate_id),
        ).fetchone()
        if existing is not None:
            return {"id": existing[0], "canonical_id": canonical_id, "duplicate_id": duplicate_id}
        dup_id = uuid.uuid4().hex[:16]
        conn.execute(
            "INSERT INTO duplicates(id, canonical_id, duplicate_id, method, similarity, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (dup_id, canonical_id, duplicate_id, method, similarity, _now()),
        )
        conn.commit()
        return {
            "id": dup_id,
            "canonical_id": canonical_id,
            "duplicate_id": duplicate_id,
            "method": method,
            "similarity": similarity,
        }


def run_dedup_pass(limit: int = 50) -> dict:
    """Advance sources with status='extracted' through dedup: exact-identity
    duplicates and preprint/published pairs are marked superseded; near-dup
    suggestions are recorded but left for human review; everyone else moves on
    to 'deduped'."""
    from . import registry

    processed = 0
    marked_duplicate = 0
    preprint_links = 0
    near_dup_suggestions = 0

    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        rows = conn.execute(
            "SELECT * FROM sources WHERE status = 'extracted' ORDER BY first_seen_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
        sources = [db.row_to_dict(r, columns) for r in rows]

    for source in sources:
        processed += 1

        with db.connect() as conn:
            link = find_preprint_published_link(conn, source)
        handled_as_preprint = False
        if link is not None:
            preprint = registry.get_source(link["preprint_id"])
            # Both sides of a pair can independently rediscover this same link
            # within one pass (each gets its own turn in this loop) - only act
            # once, the first time the preprint side isn't superseded yet.
            if preprint["status"] != "superseded" and db.is_status_transition_allowed(
                preprint["status"], "superseded"
            ):
                record_duplicate(link["published_id"], link["preprint_id"], "preprint_of", 1.0)
                registry.set_status(
                    link["preprint_id"], "superseded",
                    note=f"preprint of {link['published_id']}",
                )
                preprint_links += 1
                if link["preprint_id"] == source["id"]:
                    handled_as_preprint = True
        if handled_as_preprint:
            marked_duplicate += 1
            continue  # source itself is the preprint just superseded above

        with db.connect() as conn:
            dup = find_duplicate_of(conn, source)

        if dup is None:
            registry.set_status(source["id"], "deduped")
        elif dup["method"] in _EXACT_METHODS:
            record_duplicate(dup["canonical_id"], source["id"], dup["method"], dup["similarity"])
            registry.set_status(
                source["id"], "superseded",
                note=f"duplicate of {dup['canonical_id']} via {dup['method']}",
            )
            marked_duplicate += 1
        else:
            # near_dup_shingles: suggestion only, never auto-superseded.
            record_duplicate(dup["canonical_id"], source["id"], dup["method"], dup["similarity"])
            registry.set_status(
                source["id"], "deduped",
                note=(
                    f"possible near-duplicate of {dup['canonical_id']} "
                    f"(jaccard={dup['similarity']:.2f}); needs human confirmation, "
                    "see `sourceclaw dedup report`"
                ),
            )
            near_dup_suggestions += 1

    return {
        "processed": processed,
        "marked_duplicate": marked_duplicate,
        "preprint_links": preprint_links,
        "near_dup_suggestions": near_dup_suggestions,
    }


def report() -> dict:
    """Summary for `sourceclaw dedup report` (WP-21 step 4): counts by method and
    the list of near-dup suggestions still awaiting human confirmation (i.e. not
    yet superseded/rejected by a reviewer)."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT d.id, d.canonical_id, d.duplicate_id, d.method, d.similarity, d.created_at, "
            "s.title, s.status FROM duplicates d JOIN sources s ON s.id = d.duplicate_id "
            "ORDER BY d.created_at DESC"
        ).fetchall()

    by_method: dict = {}
    entries = []
    pending_review = []
    for dup_id, canonical_id, duplicate_id, method, similarity, created_at, title, status in rows:
        by_method[method] = by_method.get(method, 0) + 1
        entry = {
            "id": dup_id,
            "canonical_id": canonical_id,
            "duplicate_id": duplicate_id,
            "duplicate_title": title,
            "duplicate_status": status,
            "method": method,
            "similarity": similarity,
            "created_at": created_at,
        }
        entries.append(entry)
        if method == "near_dup_shingles" and status != "superseded":
            pending_review.append(entry)

    return {
        "total": len(entries),
        "by_method": by_method,
        "pending_human_review": pending_review,
        "entries": entries,
    }
