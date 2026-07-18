"""sourceclaw_core.registry - source CRUD, minimal dedup-on-insert, and the
source status state machine (section 9.3/9.4/9.9 of the mestrado plan)."""
import json
import time
import uuid
from typing import Any

from . import db


def _now() -> float:
    return time.time()


def _candidate_authors(candidate: dict) -> list[str]:
    authors = candidate.get("authors") or []
    if isinstance(authors, str):
        return [a.strip() for a in authors.split(";") if a.strip()]
    return [str(a).strip() for a in authors if str(a).strip()]


def _find_existing_by_doi(conn, doi_norm: str) -> tuple | None:
    if not doi_norm:
        return None
    return conn.execute("SELECT * FROM sources WHERE doi = ?", (doi_norm,)).fetchone()


def _find_existing_by_title(conn, title_norm: str, year, first_author: str, doi_norm: str = "") -> tuple | None:
    if not title_norm:
        return None
    row = conn.execute(
        "SELECT * FROM sources WHERE title_norm = ? AND (year IS ? OR year = ?)",
        (title_norm, year, year),
    ).fetchone()
    if row is None:
        return None
    columns = db.table_columns(conn, "sources")
    existing = db.row_to_dict(row, columns)
    if first_author:
        existing_authors = json.loads(existing.get("authors_json") or "[]")
        if existing_authors and db.first_author_family(existing_authors) != first_author:
            return None
    existing_doi = existing.get("doi") or ""
    if doi_norm and existing_doi and doi_norm != existing_doi:
        # Same title/author/year but two distinct DOIs - e.g. an arXiv preprint
        # and its later publisher DOI. Keep them as separate rows: WP-21's dedup
        # pass links this as preprint->published (superseded, never fused)
        # instead of merging blindly here and losing one of the two DOIs.
        return None
    return row


def upsert_source(candidate: dict, connector: str | None = None) -> dict:
    """Insert a new discovered source, or merge into an existing one found via the
    minimal DOI -> normalized-title identity cascade (section 9.8, core only —
    content-hash/near-dup fingerprinting is WP-21's job)."""
    source_type = candidate.get("type") or "article"
    if source_type not in db.SOURCE_TYPES:
        source_type = "article"

    title = candidate.get("title") or ""
    title_norm = db.normalize_title(title)
    doi_norm = db.normalize_doi(candidate.get("doi") or "")
    year = candidate.get("year")
    authors = _candidate_authors(candidate)
    first_author = db.first_author_family(authors)

    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        existing = _find_existing_by_doi(conn, doi_norm) if doi_norm else None
        method = "doi" if existing is not None else None
        if existing is None and title_norm:
            existing = _find_existing_by_title(conn, title_norm, year, first_author, doi_norm)
            method = "title_authors_year" if existing is not None else None

        now = _now()
        if existing is not None:
            row = db.row_to_dict(existing, columns)
            updates: dict[str, Any] = {"updated_at": now}
            for field, value in (
                ("abstract", candidate.get("abstract")),
                ("venue", candidate.get("venue")),
                ("language", candidate.get("language")),
                ("url_canonical", candidate.get("url_canonical")),
                ("doi", doi_norm or None),
                ("license_note", candidate.get("license_note")),
            ):
                if not row.get(field) and value:
                    updates[field] = value
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE sources SET {set_clause} WHERE id = ?",
                [*updates.values(), row["id"]],
            )
            conn.commit()
            merged = db.row_to_dict(
                conn.execute("SELECT * FROM sources WHERE id = ?", (row["id"],)).fetchone(),
                columns,
            )
            merged["_merged"] = True
            merged["_merge_method"] = method
            return merged

        source_id = uuid.uuid4().hex[:16]
        row = {c: None for c in columns}
        row.update(
            {
                "id": source_id,
                "type": source_type,
                "title": title or None,
                "title_norm": title_norm or None,
                "abstract": candidate.get("abstract"),
                "year": int(year) if year not in (None, "") else None,
                "doi": doi_norm or None,
                "url": candidate.get("url"),
                "url_canonical": candidate.get("url_canonical") or candidate.get("url"),
                "patent_id": candidate.get("patent_id"),
                "authors_json": json.dumps(authors, ensure_ascii=False),
                "venue": candidate.get("venue"),
                "language": candidate.get("language"),
                "first_seen_at": now,
                "updated_at": now,
                "status": "discovered",
                "connector": connector or candidate.get("connector"),
                "license_note": candidate.get("license_note"),
            }
        )
        placeholders = ", ".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO sources({', '.join(columns)}) VALUES ({placeholders})",
            [row.get(c) for c in columns],
        )
        conn.commit()
        created = db.row_to_dict(
            conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone(),
            columns,
        )
        created["_merged"] = False
        created["_merge_method"] = None
        return created


def get_source(source_id: str) -> dict:
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown source id: {source_id}"}
        return db.row_to_dict(row, columns)


def get_source_by_url(url: str) -> dict | None:
    """WP-20: cheap "have we already seen this feed item" check, so a repeat
    `feeds run` skips known URLs outright instead of relying on the heavier
    post-extraction dedup cascade (WP-21) to clean up after the fact."""
    if not url:
        return None
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        row = conn.execute(
            "SELECT * FROM sources WHERE (url = ? OR url_canonical = ?) AND status != 'superseded' LIMIT 1",
            (url, url),
        ).fetchone()
        return db.row_to_dict(row, columns) if row is not None else None


def get_source_by_content_sha(content_sha256: str) -> dict | None:
    """WP-20: for `kind: page` feed entries (no per-item identity, just a page
    re-checked on every run) - if the fetched content hash matches an existing
    non-superseded source, the page hasn't changed since last run, skip re-insert."""
    if not content_sha256:
        return None
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        row = conn.execute(
            "SELECT * FROM sources WHERE content_sha256 = ? AND status != 'superseded' LIMIT 1",
            (content_sha256,),
        ).fetchone()
        return db.row_to_dict(row, columns) if row is not None else None


def record_feed_run(
    feed_name: str, new_items: int, last_item_at: float | None, error: str | None = None
) -> dict:
    now = time.time()
    with db.connect() as conn:
        existing = conn.execute(
            "SELECT last_item_at FROM feed_runs WHERE feed_name = ?", (feed_name,)
        ).fetchone()
        # A run with zero new items must not erase the last time this feed DID
        # have something new - that's exactly the signal silence-detection needs.
        effective_last_item_at = last_item_at or (existing[0] if existing else None)
        conn.execute(
            "INSERT INTO feed_runs(feed_name, last_run_at, last_item_at, last_new_items, last_error) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(feed_name) DO UPDATE SET "
            "last_run_at = excluded.last_run_at, last_item_at = excluded.last_item_at, "
            "last_new_items = excluded.last_new_items, last_error = excluded.last_error",
            (feed_name, now, effective_last_item_at, new_items, error),
        )
        conn.commit()
    return {
        "feed_name": feed_name,
        "last_run_at": now,
        "last_item_at": effective_last_item_at,
        "last_new_items": new_items,
        "last_error": error,
    }


def list_feed_runs() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT feed_name, last_run_at, last_item_at, last_new_items, last_error "
            "FROM feed_runs ORDER BY feed_name ASC"
        ).fetchall()
    return [
        {
            "feed_name": r[0],
            "last_run_at": r[1],
            "last_item_at": r[2],
            "last_new_items": r[3],
            "last_error": r[4],
        }
        for r in rows
    ]


def _filter_clause(
    status: str | None, source_type: str | None, doi: str | None, search: str | None
) -> tuple[str, list[Any]]:
    clauses = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if source_type:
        clauses.append("type = ?")
        params.append(source_type)
    if doi:
        clauses.append("doi = ?")
        params.append(db.normalize_doi(doi))
    if search:
        clauses.append("(title LIKE ? OR abstract LIKE ?)")
        params.extend([f"%{search}%", f"%{search}%"])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def list_sources(
    status: str | None = None,
    source_type: str | None = None,
    doi: str | None = None,
    search: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict]:
    where, params = _filter_clause(status, source_type, doi, search)
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        rows = conn.execute(
            f"SELECT * FROM sources {where} ORDER BY first_seen_at DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return [db.row_to_dict(r, columns) for r in rows]


def count_sources(
    status: str | None = None,
    source_type: str | None = None,
    doi: str | None = None,
    search: str | None = None,
) -> int:
    where, params = _filter_clause(status, source_type, doi, search)
    with db.connect() as conn:
        row = conn.execute(f"SELECT COUNT(*) FROM sources {where}", params).fetchone()
        return int(row[0]) if row else 0


def list_searches(limit: int = 50) -> list[dict]:
    """Most recent saved searches (WP-22): every `sourceclaw search` call records
    one here, so this doubles as history and as the base for re-running a query."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, query, connectors_json, created_at, schedule, last_run_at "
            "FROM searches ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": r[0],
            "query": r[1],
            "connectors": json.loads(r[2]) if r[2] else [],
            "created_at": r[3],
            "schedule": r[4],
            "last_run_at": r[5],
        }
        for r in rows
    ]


def get_search(search_id: str) -> dict:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id, query, connectors_json, created_at, schedule, last_run_at "
            "FROM searches WHERE id = ?",
            (search_id,),
        ).fetchone()
    if row is None:
        return {"error": f"Unknown search id: {search_id}"}
    return {
        "id": row[0],
        "query": row[1],
        "connectors": json.loads(row[2]) if row[2] else [],
        "created_at": row[3],
        "schedule": row[4],
        "last_run_at": row[5],
    }


def touch_search(search_id: str, when: float) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE searches SET last_run_at = ? WHERE id = ?", (when, search_id))
        conn.commit()


def set_search_schedule(search_id: str, schedule: str | None) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM searches WHERE id = ?", (search_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown search id: {search_id}"}
        conn.execute(
            "UPDATE searches SET schedule = ? WHERE id = ?",
            (schedule or None, search_id),
        )
        conn.commit()
    return get_search(search_id)


def set_status(
    source_id: str,
    new_status: str,
    note: str | None = None,
    decision: str | None = None,
) -> dict:
    if new_status not in db.SOURCE_STATUSES:
        return {"error": f"Unknown status: {new_status}"}

    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown source id: {source_id}"}
        current = db.row_to_dict(row, columns)

        if not db.is_status_transition_allowed(current["status"], new_status):
            return {
                "error": f"Invalid status transition: {current['status']} -> {new_status}",
                "allowed": sorted(db.allowed_next_statuses(current["status"])),
            }

        if new_status == "approved":
            has_verifiable_id = bool(current.get("doi") or current.get("url"))
            if not has_verifiable_id and not (note or "").strip():
                return {
                    "error": (
                        "Cannot approve a source without a verifiable DOI/URL "
                        "unless a manual review note justifies it"
                    ),
                }

        updates: dict[str, Any] = {"status": new_status, "updated_at": _now()}
        if note is not None:
            updates["review_note"] = note
        if decision is not None:
            updates["review_decision"] = decision
        elif new_status in ("approved", "rejected"):
            updates["review_decision"] = new_status

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE sources SET {set_clause} WHERE id = ?",
            [*updates.values(), source_id],
        )
        conn.commit()
        return db.row_to_dict(
            conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone(),
            columns,
        )


def record_extraction(
    source_id: str,
    extractor: str,
    confidence: float | None,
    pages: int | None,
    warnings: list[str] | None = None,
) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO extractions(id, source_id, extractor, confidence, pages, warnings_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex[:16],
                source_id,
                extractor,
                confidence,
                pages,
                json.dumps(warnings or [], ensure_ascii=False),
                _now(),
            ),
        )
        conn.commit()


def update_fields(source_id: str, **fields: Any) -> dict:
    """Direct field update (e.g. content_sha256/text_path/raw_path/scores) with no
    status-machine involvement — used by the fetch/extract/score pipeline stages."""
    with db.connect() as conn:
        columns = db.table_columns(conn, "sources")
        row = conn.execute("SELECT id FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown source id: {source_id}"}
        clean = {k: v for k, v in fields.items() if k in columns}
        clean["updated_at"] = _now()
        set_clause = ", ".join(f"{k} = ?" for k in clean)
        conn.execute(
            f"UPDATE sources SET {set_clause} WHERE id = ?",
            [*clean.values(), source_id],
        )
        conn.commit()
        return db.row_to_dict(
            conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone(),
            columns,
        )
