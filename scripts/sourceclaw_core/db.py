"""sourceclaw_core.db - SQLite schema and shared helpers for the sourceclaw sidecar (WP-18).

Single database `agent/sources/sources.db` shared by registry/queue/dedup/score.
Mirrors the schema in section 9.3 of the mestrado performance plan.
"""
import os
import re
import sqlite3
import unicodedata
from pathlib import Path


def _project_root() -> Path:
    env = os.environ.get("TONECLAW_ROOT")
    if env:
        p = Path(env)
        if p.exists():
            return p
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()
SOURCES_DIR = PROJECT_ROOT / "agent" / "sources"
DB_PATH = SOURCES_DIR / "sources.db"
RAW_DIR = SOURCES_DIR / "raw"
TEXT_DIR = SOURCES_DIR / "text"
CACHE_DIR = SOURCES_DIR / "cache"
FEEDS_CONFIG_PATH = SOURCES_DIR / "feeds.yaml"

# Source-level state machine (section 9.4). "failed" / "superseded" are reachable
# from most active states (network error, or dedup finding a newer/canonical dup).
SOURCE_STATUSES = [
    "discovered",
    "queued",
    "fetched",
    "extracted",
    "deduped",
    "scored",
    "in_review",
    "approved",
    "rejected",
    "superseded",
    "failed",
]

_FORWARD_STATUS = {
    "discovered": {"queued", "failed", "rejected"},
    "queued": {"fetched", "failed", "rejected"},
    "fetched": {"extracted", "failed", "rejected"},
    "extracted": {"deduped", "superseded", "failed", "rejected"},
    "deduped": {"scored", "superseded", "failed", "rejected"},
    "scored": {"in_review", "superseded", "failed", "rejected"},
    "in_review": {"approved", "rejected", "superseded"},
    "approved": {"superseded"},
    "rejected": {"in_review"},
    "superseded": set(),
    "failed": {"discovered", "queued", "rejected"},
}

SOURCE_TYPES = {
    "article",
    "preprint",
    "patent",
    "news",
    "report",
    "standard",
    "official_doc",
    "dataset",
}

# fetch_queue.state — distinct from sources.status; tracks the fetch attempt itself.
QUEUE_STATES = ["pending", "fetching", "done", "failed", "blocked_robots", "rate_limited"]

MAX_QUEUE_ATTEMPTS = 5


def allowed_next_statuses(current: str) -> set:
    return _FORWARD_STATUS.get(current, set())


def is_status_transition_allowed(current: str, target: str) -> bool:
    if current == target:
        return True
    return target in allowed_next_statuses(current)


def ensure_dirs() -> None:
    SOURCES_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in normalized if not unicodedata.combining(c))


def normalize_title(title: str) -> str:
    """Lowercase, accent-stripped, punctuation-collapsed title for identity matching."""
    text = strip_accents(str(title or "")).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_doi(doi: str) -> str:
    text = str(doi or "").strip().lower()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text)
    text = text.removeprefix("doi:")
    return text.strip()


def normalize_patent_family(patent_id: str) -> str:
    """Collapse a patent number to its family (drop punctuation/spaces and the
    trailing kind code, e.g. 'US 10,123,456 B2' and 'US-10123456-A1' both become
    'US10123456') so different publication stages of the same patent match."""
    text = re.sub(r"[\s,.\-]", "", str(patent_id or "")).upper()
    if not text:
        return ""
    return re.sub(r"[A-Z]\d{0,2}$", "", text)


def first_author_family(authors_json_list) -> str:
    """authors_json_list: list of strings like 'Family, Given' or a bare name."""
    if not authors_json_list:
        return ""
    first = str(authors_json_list[0]).strip()
    family = first.split(",")[0].strip() if "," in first else (first.split()[-1] if first else "")
    return strip_accents(family).lower()


def connect() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sources (
          id TEXT PRIMARY KEY,
          type TEXT NOT NULL,
          title TEXT,
          title_norm TEXT,
          abstract TEXT,
          year INTEGER,
          doi TEXT,
          url TEXT,
          url_canonical TEXT,
          patent_id TEXT,
          authors_json TEXT,
          venue TEXT,
          language TEXT,
          content_sha256 TEXT,
          pdf_fingerprint TEXT,
          first_seen_at REAL NOT NULL,
          updated_at REAL NOT NULL,
          status TEXT NOT NULL DEFAULT 'discovered',
          trust_score REAL,
          relevance_score REAL,
          review_decision TEXT,
          review_note TEXT,
          raw_path TEXT,
          text_path TEXT,
          access_date REAL,
          connector TEXT,
          license_note TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_doi ON sources(doi)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_status ON sources(status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_title_norm ON sources(title_norm)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_content_sha ON sources(content_sha256)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fetch_queue (
          id TEXT PRIMARY KEY,
          source_id TEXT NOT NULL,
          url TEXT NOT NULL,
          priority INTEGER NOT NULL DEFAULT 0,
          attempts INTEGER NOT NULL DEFAULT 0,
          next_attempt_at REAL NOT NULL DEFAULT 0,
          state TEXT NOT NULL DEFAULT 'pending',
          error TEXT,
          created_at REAL NOT NULL,
          updated_at REAL NOT NULL,
          FOREIGN KEY(source_id) REFERENCES sources(id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_queue_state ON fetch_queue(state, next_attempt_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_queue_source ON fetch_queue(source_id)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS extractions (
          id TEXT PRIMARY KEY,
          source_id TEXT NOT NULL,
          extractor TEXT,
          confidence REAL,
          pages INTEGER,
          warnings_json TEXT,
          created_at REAL NOT NULL,
          FOREIGN KEY(source_id) REFERENCES sources(id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_extractions_source ON extractions(source_id)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS duplicates (
          id TEXT PRIMARY KEY,
          canonical_id TEXT NOT NULL,
          duplicate_id TEXT NOT NULL,
          method TEXT NOT NULL,
          similarity REAL,
          created_at REAL NOT NULL,
          FOREIGN KEY(canonical_id) REFERENCES sources(id),
          FOREIGN KEY(duplicate_id) REFERENCES sources(id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_duplicates_canonical ON duplicates(canonical_id)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS searches (
          id TEXT PRIMARY KEY,
          query TEXT NOT NULL,
          connectors_json TEXT,
          created_at REAL NOT NULL,
          schedule TEXT,
          last_run_at REAL
        )
        """
    )

    # WP-20: per-feed run history, so `sourceclaw status`/`feeds list` can flag a
    # feed that has gone silent (risk note: "feeds mudam/morrem").
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feed_runs (
          feed_name TEXT PRIMARY KEY,
          last_run_at REAL,
          last_item_at REAL,
          last_new_items INTEGER,
          last_error TEXT
        )
        """
    )

    _ensure_fts(conn)
    conn.commit()
    return conn


def _ensure_fts(conn: sqlite3.Connection) -> None:
    """Best-effort FTS5 index over title+abstract+text; degrades silently if fts5
    is not compiled into this Python's sqlite3 (rare, but not guaranteed)."""
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS sources_fts USING fts5("
            "id UNINDEXED, title, abstract, text)"
        )
    except sqlite3.OperationalError:
        pass


def fts_available(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='sources_fts'"
    ).fetchone()
    return row is not None


def reindex_fts(conn: sqlite3.Connection, source_id: str, title: str, abstract: str, text: str) -> None:
    if not fts_available(conn):
        return
    conn.execute("DELETE FROM sources_fts WHERE id = ?", (source_id,))
    conn.execute(
        "INSERT INTO sources_fts(id, title, abstract, text) VALUES (?, ?, ?, ?)",
        (source_id, title or "", abstract or "", text or ""),
    )


def search_fts(conn: sqlite3.Connection, query: str, limit: int = 25) -> list[str]:
    """Return matching source ids, or [] if FTS5 is unavailable (caller falls back to LIKE)."""
    if not fts_available(conn) or not query.strip():
        return []
    try:
        rows = conn.execute(
            "SELECT id FROM sources_fts WHERE sources_fts MATCH ? LIMIT ?",
            (query, limit),
        ).fetchall()
        return [r[0] for r in rows]
    except sqlite3.OperationalError:
        return []


def row_to_dict(row: tuple, columns: list[str]) -> dict:
    return dict(zip(columns, row))


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
