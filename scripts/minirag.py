"""
minirag.py - Local RAG engine for ToneClaw Phase 3.

Features:
- Spike 2-3 combinations of embedding/store/chunking over 10+ PDFs
- Select and persist active stack
- Batch ingestion with dedup, metadata, retries
- Query local index with similarity scoring
- Scientific benchmark with objective scoring
"""
import sys
import os
import json
import re
import time
import math
import hashlib
import sqlite3
from pathlib import Path
from typing import Any

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


VERSION = "0.4.0"


def _project_root() -> Path:
    env = os.environ.get("TONECLAW_ROOT")
    if env:
        p = Path(env)
        if p.exists():
            return p
    return Path(__file__).resolve().parents[1]


PROJECT_ROOT = _project_root()
RAG_DIR = PROJECT_ROOT / "agent" / "rag_v1"
INDEX_DIR = RAG_DIR / "indexes"
ACTIVE_STACK_FILE = RAG_DIR / "active_stack.json"
SPIKE_REPORT_FILE = RAG_DIR / "spike_report.json"
META_DB = RAG_DIR / "metadata.db"
DEFAULT_BENCHMARK_FILE = PROJECT_ROOT / "agent" / "benchmarks" / "materials_questions.json"
CORPORA_DIR = PROJECT_ROOT / "agent" / "rag_corpora"


COMBOS: dict[str, dict[str, Any]] = {
    "hash256_jsonl_sentence": {
        "embedding": "hash",
        "dim": 256,
        "store": "jsonl",
        "chunking": "sentence",
    },
    "hash256_jsonl_paragraph": {
        "embedding": "hash",
        "dim": 256,
        "store": "jsonl",
        "chunking": "paragraph",
    },
    "hash512_sqlite_paragraph": {
        "embedding": "hash",
        "dim": 512,
        "store": "sqlite",
        "chunking": "paragraph",
    },
    "ollama_sqlite_paragraph": {
        "embedding": "ollama_embeddings",
        "dim": 768,
        "store": "sqlite",
        "chunking": "paragraph",
    },
}
DEFAULT_COMBO = "hash256_jsonl_paragraph"


def _ensure_dirs() -> None:
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    RAG_DIR.mkdir(parents=True, exist_ok=True)


def _meta_connect() -> sqlite3.Connection:
    _ensure_dirs()
    conn = sqlite3.connect(str(META_DB))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS docs (
          doc_id TEXT PRIMARY KEY,
          sha256 TEXT NOT NULL,
          source_path TEXT NOT NULL,
          title TEXT,
          size_bytes INTEGER,
          mtime REAL,
          ingested_at REAL,
          combo TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_sha_combo ON docs(sha256, combo)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chunks (
          chunk_id TEXT PRIMARY KEY,
          doc_id TEXT NOT NULL,
          combo TEXT NOT NULL,
          chunk_index INTEGER NOT NULL,
          source TEXT NOT NULL,
          page INTEGER,
          char_offset INTEGER,
          text TEXT NOT NULL,
          vector TEXT NOT NULL,
          FOREIGN KEY(doc_id) REFERENCES docs(doc_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_combo ON chunks(combo)")
    existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(chunks)").fetchall()}
    if "char_offset" not in existing_cols:
        conn.execute("ALTER TABLE chunks ADD COLUMN char_offset INTEGER")
    conn.commit()
    return conn


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9]{2,}", text.lower())


def _embed_hash(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    toks = _tokenize(text)
    if not toks:
        return vec
    for tok in toks:
        idx = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def embed(text: str, provider: str = "hash", dim: int = 256) -> list[float]:
    provider = str(provider or "hash").strip().lower()
    if provider == "hash":
        return _embed_hash(text, dim)

    if provider == "local_sentence_transformers":
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except Exception as exc:
            raise RuntimeError(
                "Embedding provider local_sentence_transformers unavailable: install sentence-transformers"
            ) from exc
        model_name = os.environ.get("MINIRAG_SENTENCE_TRANSFORMER_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        model = SentenceTransformer(model_name)
        vector = model.encode([text], normalize_embeddings=True)[0]
        return [float(x) for x in list(vector)[:dim]]

    if provider == "ollama_embeddings":
        payload = json.dumps({"model": os.environ.get("MINIRAG_OLLAMA_EMBED_MODEL", "nomic-embed-text"), "prompt": text}).encode("utf-8")
        endpoint = f"{os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')}/api/embeddings"
        try:
            import urllib.request

            req = urllib.request.Request(endpoint, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            vector = data.get("embedding", [])
            if not isinstance(vector, list) or not vector:
                raise RuntimeError("empty embedding response")
            vector = [float(x) for x in vector[:dim]]
            norm = math.sqrt(sum(v * v for v in vector))
            if norm > 0:
                vector = [v / norm for v in vector]
            return vector
        except Exception as exc:
            raise RuntimeError("Embedding provider ollama_embeddings unavailable: Ollama embeddings request failed") from exc

    raise RuntimeError(f"Unknown embedding provider: {provider}")


def embed_with_fallback(text: str, provider: str, dim: int) -> list[float]:
    """Embed with the configured provider; degrade to the offline hash embedding on failure.

    Network-dependent providers (Ollama, sentence-transformers) can go down mid-session
    (model not pulled, service not running). Falling back keeps ingestion/query working
    offline instead of hard-failing the whole RAG pipeline.
    """
    provider = str(provider or "hash").strip().lower()
    if provider == "hash":
        return _embed_hash(text, dim)
    try:
        return embed(text, provider, dim)
    except RuntimeError as exc:
        print(f"[minirag] embedding provider '{provider}' failed, falling back to hash: {exc}", file=sys.stderr)
        return _embed_hash(text, dim)


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b)))


def _lexical_overlap_score(query_text: str, chunk_text: str) -> float:
    query_terms = set(_tokenize(query_text))
    if not query_terms:
        return 0.0
    chunk_terms = set(_tokenize(chunk_text))
    if not chunk_terms:
        return 0.0
    overlap = query_terms & chunk_terms
    return len(overlap) / len(query_terms)


def _combined_rerank_score(query_text: str, chunk_text: str, cosine_score: float) -> float:
    lexical = _lexical_overlap_score(query_text, chunk_text)
    must_bonus = 0.05 if lexical >= 0.5 else 0.0
    return (0.75 * cosine_score) + (0.25 * lexical) + must_bonus


def _split_long(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    out = []
    i = 0
    while i < len(text):
        part = text[i:i + max_chars]
        out.append(part)
        if i + max_chars >= len(text):
            break
        i += max_chars - overlap
    return out


def _chunk_sentence_with_offsets(text: str) -> list[tuple[str, int]]:
    raw = re.split(r"(?<=[.!?])\s+", text)
    out: list[tuple[str, int]] = []
    cursor = 0
    for s in raw:
        s = s.strip()
        idx = text.find(s, cursor) if s else -1
        base_off = idx if idx >= 0 else cursor
        if len(s) >= 40:
            for part in _split_long(s, max_chars=700, overlap=100):
                sub_idx = s.find(part)
                out.append((part, base_off + max(sub_idx, 0)))
        if idx >= 0:
            cursor = idx + len(s)
    return out


def _chunk_paragraph_with_offsets(text: str) -> list[tuple[str, int]]:
    raw_parts = [p for p in re.split(r"\n\s*\n+", text)]
    out: list[tuple[str, int]] = []
    cursor = 0
    for raw in raw_parts:
        p = raw.strip()
        idx = text.find(p, cursor) if p else -1
        base_off = idx if idx >= 0 else cursor
        if len(p) >= 60:
            for part in _split_long(p, max_chars=1000, overlap=150):
                sub_idx = p.find(part)
                out.append((part, base_off + max(sub_idx, 0)))
        if idx >= 0:
            cursor = idx + len(p)
    return out


def _chunk_sentence(text: str) -> list[str]:
    return [c for c, _off in _chunk_sentence_with_offsets(text)]


def _chunk_paragraph(text: str) -> list[str]:
    return [c for c, _off in _chunk_paragraph_with_offsets(text)]


def _chunk_pages_with_offsets(pages: list[str], chunking: str) -> list[tuple[str, int | None, int]]:
    """Return (chunk_text, page_number, char_offset_within_page) for each chunk.

    page_number is 1-based and only meaningful for multi-page sources (PDF); it is
    None for single-blob sources (txt/md), which instead rely on char offset.
    """
    chunker = _chunk_sentence_with_offsets if chunking == "sentence" else _chunk_paragraph_with_offsets
    multi_page = len(pages) > 1
    out: list[tuple[str, int | None, int]] = []
    for i, page_text in enumerate(pages, start=1):
        page_num = i if multi_page else None
        for chunk_text, offset in chunker(page_text):
            out.append((chunk_text, page_num, offset))
    return out


def _extract_text_naive_pdf(path: Path) -> str:
    data = path.read_bytes()
    decoded = data.decode("latin-1", errors="ignore")
    strings = re.findall(r"\(([^\)]{20,})\)", decoded)
    if strings:
        return "\n".join(strings)
    return re.sub(r"\s+", " ", decoded)


def _extract_pages(path: Path) -> list[str]:
    """Split a document into page-level text blocks (PDF) or a single blob (txt/md).
    PDF extraction is WP-12's picoclaw_core.docops.extract_pdf (pdfplumber, column-
    aware, with the same naive-regex fallback baked in) - shared with picoclaw's
    pdf_extract tool rather than reimplemented here a second time. picoclaw_core's
    __init__.py has no eager submodule imports, so pulling in just docops.py (pure
    stdlib at module level; pdfplumber itself is an optional, lazily-imported dep
    inside docops.py) stays cheap and doesn't drag in the rest of picoclaw_core."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from picoclaw_core.docops import extract_pdf as _docops_extract_pdf

            result = _docops_extract_pdf(str(path))
            pages = [p["text"] for p in result["pages"] if p["text"].strip()]
            if pages:
                return pages
        except Exception:
            pass
        naive = _extract_text_naive_pdf(path)
        return [naive] if naive.strip() else []

    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        text = path.read_bytes().decode("latin-1", errors="ignore")
    return [text] if text.strip() else []


def _doc_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _active_combo() -> str:
    _ensure_dirs()
    if ACTIVE_STACK_FILE.exists():
        try:
            data = json.loads(ACTIVE_STACK_FILE.read_text(encoding="utf-8"))
            combo = str(data.get("combo", "")).strip()
            if combo in COMBOS:
                return combo
        except Exception:
            pass
    return DEFAULT_COMBO


def _set_active_combo(combo: str) -> dict:
    if combo not in COMBOS:
        return {"error": f"Unknown combo: {combo}", "available": sorted(COMBOS.keys())}
    _ensure_dirs()
    ACTIVE_STACK_FILE.write_text(
        json.dumps({"combo": combo, "updated_at": time.time()}, indent=2),
        encoding="utf-8",
    )
    return {"active_combo": combo}


def _jsonl_path(combo: str) -> Path:
    return INDEX_DIR / f"{combo}.jsonl"


def _clear_combo_store(combo: str) -> None:
    spec = COMBOS[combo]
    if spec["store"] == "jsonl":
        p = _jsonl_path(combo)
        if p.exists():
            p.unlink()
    # Metadata tables are used for dedup regardless of store type.
    with _meta_connect() as conn:
        conn.execute("DELETE FROM chunks WHERE combo = ?", (combo,))
        conn.execute("DELETE FROM docs WHERE combo = ?", (combo,))
        conn.commit()


def _doc_already_ingested(conn: sqlite3.Connection, sha256: str, combo: str) -> bool:
    row = conn.execute("SELECT 1 FROM docs WHERE sha256 = ? AND combo = ? LIMIT 1", (sha256, combo)).fetchone()
    return bool(row)


def ingest_file(path: Path, combo: str) -> dict:
    if combo not in COMBOS:
        return {"error": f"Unknown combo: {combo}"}
    if not path.exists() or not path.is_file():
        return {"error": f"File not found: {path}"}

    spec = COMBOS[combo]
    sha = _doc_sha(path)
    doc_id = sha[:16]

    with _meta_connect() as conn:
        if _doc_already_ingested(conn, sha, combo):
            return {"doc_id": doc_id, "combo": combo, "status": "dedup_skipped", "source": str(path)}

        pages = _extract_pages(path)
        if not pages or sum(len(p) for p in pages) < 40:
            return {"error": f"Unable to extract useful text: {path}"}

        chunk_triples = _chunk_pages_with_offsets(pages, spec["chunking"])
        if not chunk_triples:
            return {"error": f"No chunks generated: {path}"}

        now = time.time()
        conn.execute(
            """
            INSERT OR REPLACE INTO docs(doc_id, sha256, source_path, title, size_bytes, mtime, ingested_at, combo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc_id,
                sha,
                str(path),
                path.name,
                path.stat().st_size,
                path.stat().st_mtime,
                now,
                combo,
            ),
        )

        rows = []
        for i, (chunk, page_num, offset) in enumerate(chunk_triples):
            cid_src = f"{doc_id}:{combo}:{i}:{chunk[:32]}"
            chunk_id = hashlib.sha1(cid_src.encode("utf-8")).hexdigest()[:20]
            try:
                vec = embed_with_fallback(chunk, str(spec.get("embedding", "hash")), int(spec["dim"]))
            except RuntimeError as exc:
                return {"error": str(exc)}
            rows.append(
                {
                    "chunk_id": chunk_id,
                    "doc_id": doc_id,
                    "combo": combo,
                    "chunk_index": i,
                    "source": path.name,
                    "page": page_num,
                    "offset": offset,
                    "text": chunk,
                    "vector": vec,
                }
            )

        if spec["store"] == "jsonl":
            out = _jsonl_path(combo)
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("a", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        else:
            for row in rows:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO chunks(chunk_id, doc_id, combo, chunk_index, source, page, char_offset, text, vector)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["chunk_id"],
                        row["doc_id"],
                        row["combo"],
                        row["chunk_index"],
                        row["source"],
                        row["page"],
                        row["offset"],
                        row["text"],
                        json.dumps(row["vector"]),
                    ),
                )

        conn.commit()

    return {
        "doc_id": doc_id,
        "combo": combo,
        "status": "ingested",
        "source": str(path),
        "chunks": len(chunk_triples),
    }


def ingest_batch(directory: Path, combo: str, retries: int = 2, recursive: bool = True) -> dict:
    if combo not in COMBOS:
        return {"error": f"Unknown combo: {combo}"}
    if not directory.exists() or not directory.is_dir():
        return {"error": f"Directory not found: {directory}"}

    pattern = "**/*" if recursive else "*"
    candidates = [
        p for p in directory.glob(pattern)
        if p.is_file() and p.suffix.lower() in {".pdf", ".txt", ".md"}
    ]

    results = []
    ok = 0
    dedup = 0
    failed = 0

    for path in candidates:
        attempt = 0
        last = None
        while attempt <= retries:
            attempt += 1
            last = ingest_file(path, combo)
            if "error" not in last:
                break
        if not last:
            continue
        last["attempts"] = attempt
        results.append(last)

        if last.get("status") == "ingested":
            ok += 1
        elif last.get("status") == "dedup_skipped":
            dedup += 1
        else:
            failed += 1

    return {
        "combo": combo,
        "directory": str(directory),
        "total_files": len(candidates),
        "ingested": ok,
        "dedup_skipped": dedup,
        "failed": failed,
        "results": results,
    }


def _doc_meta_map(conn: sqlite3.Connection, combo: str) -> dict[str, dict]:
    doc_rows = conn.execute(
        "SELECT doc_id, title, sha256, ingested_at FROM docs WHERE combo = ?",
        (combo,),
    ).fetchall()
    return {
        r[0]: {"title": r[1], "sha256": r[2], "ingested_at": r[3]}
        for r in doc_rows
    }


def _enrich_with_doc_meta(rows: list[dict], combo: str) -> list[dict]:
    if not rows:
        return rows
    with _meta_connect() as conn:
        meta = _doc_meta_map(conn, combo)
    for row in rows:
        m = meta.get(str(row.get("doc_id", "")), {})
        row["title"] = m.get("title")
        row["sha256"] = m.get("sha256")
        row["ingested_at"] = m.get("ingested_at")
    return rows


def _load_rows(combo: str) -> list[dict]:
    spec = COMBOS[combo]
    rows: list[dict] = []

    if spec["store"] == "jsonl":
        p = _jsonl_path(combo)
        if not p.exists():
            return []
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
        return _enrich_with_doc_meta(rows, combo)

    with _meta_connect() as conn:
        db_rows = conn.execute(
            "SELECT chunk_id, doc_id, combo, chunk_index, source, page, char_offset, text, vector FROM chunks WHERE combo = ?",
            (combo,),
        ).fetchall()
    for r in db_rows:
        try:
            vec = json.loads(r[8])
        except Exception:
            vec = []
        rows.append(
            {
                "chunk_id": r[0],
                "doc_id": r[1],
                "combo": r[2],
                "chunk_index": r[3],
                "source": r[4],
                "page": r[5],
                "offset": r[6],
                "text": r[7],
                "vector": vec,
            }
        )
    return _enrich_with_doc_meta(rows, combo)


MIN_RELEVANCE_SCORE = float(os.environ.get("MINIRAG_MIN_SCORE", "0.12"))


def _format_ingested_at(ts: Any) -> str | None:
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts)))
    except (TypeError, ValueError):
        return None


def query(
    text: str,
    top_k: int = 5,
    combo: str | None = None,
    rerank: str | None = None,
    snapshot: str | None = None,
) -> list[dict]:
    selected = combo or _active_combo()
    if selected not in COMBOS:
        return [{"chunk": "Invalid RAG combo", "source": "system", "score": 0.0, "covered": False}]

    snapshot_error = _validate_snapshot(snapshot, selected) if snapshot else None
    if snapshot_error:
        return [snapshot_error]

    rows = _load_rows(selected)
    if not rows:
        return [
            {
                "chunk": f"No RAG index found for combo '{selected}'. Run ingest-batch first.",
                "source": "system",
                "score": 0.0,
                "combo": selected,
                "covered": False,
            }
        ]

    dim = int(COMBOS[selected]["dim"])
    try:
        qv = embed_with_fallback(text, str(COMBOS[selected].get("embedding", "hash")), dim)
    except RuntimeError as exc:
        return [{"chunk": str(exc), "source": "system", "score": 0.0, "combo": selected, "covered": False}]

    scored = []
    for row in rows:
        vec = row.get("vector", [])
        if not isinstance(vec, list):
            continue
        cosine_score = _cosine(qv, vec)
        s = cosine_score
        if str(rerank or "").strip().lower() == "lexical":
            s = _combined_rerank_score(text, str(row.get("text", "")), cosine_score)
        if s <= 0:
            continue
        scored.append((s, row))

    scored.sort(key=lambda x: x[0], reverse=True)

    if not scored or scored[0][0] < MIN_RELEVANCE_SCORE:
        return [
            {
                "chunk": None,
                "source": "system",
                "score": round(float(scored[0][0]), 4) if scored else 0.0,
                "combo": selected,
                "snapshot": snapshot,
                "covered": False,
                "message": (
                    f"O corpus indexado (combo '{selected}') nao contem evidencia relevante para "
                    "esta pergunta. Nao invente uma resposta com base nisso -- diga explicitamente "
                    "que o corpus nao cobre o tema."
                ),
            }
        ]

    out = []
    for score, row in scored[:top_k]:
        out.append(
            {
                "chunk": str(row.get("text", ""))[:2000],
                "source": row.get("source", "unknown"),
                "score": round(float(score), 4),
                "doc_id": row.get("doc_id"),
                "chunk_id": row.get("chunk_id"),
                "title": row.get("title"),
                "page": row.get("page"),
                "offset": row.get("offset"),
                "sha256": row.get("sha256"),
                "ingested_at": _format_ingested_at(row.get("ingested_at")),
                "combo": selected,
                "snapshot": snapshot,
                "covered": True,
            }
        )
    return out


def _build_eval_queries(combo: str, max_queries: int = 40) -> list[dict]:
    rows = _load_rows(combo)
    queries = []
    seen_docs: set[str] = set()
    for row in rows:
        doc_id = str(row.get("doc_id", ""))
        text = str(row.get("text", "")).strip()
        if not doc_id or not text:
            continue
        if doc_id in seen_docs and len(queries) >= max_queries:
            continue
        toks = _tokenize(text)
        if len(toks) < 8:
            continue
        q = " ".join(toks[: min(14, len(toks))])
        queries.append({"query": q, "expected_doc_id": doc_id})
        seen_docs.add(doc_id)
        if len(queries) >= max_queries:
            break
    return queries


def _evaluate_combo(combo: str, top_k: int = 5) -> dict:
    queries = _build_eval_queries(combo)
    if not queries:
        return {"combo": combo, "queries": 0, "hit_rate": 0.0, "mrr": 0.0}

    hits = 0
    mrr_sum = 0.0
    for item in queries:
        res = query(item["query"], top_k=top_k, combo=combo)
        rr = 0.0
        for i, r in enumerate(res, start=1):
            if r.get("doc_id") == item["expected_doc_id"]:
                rr = 1.0 / i
                break
        if rr > 0:
            hits += 1
        mrr_sum += rr

    n = len(queries)
    return {
        "combo": combo,
        "queries": n,
        "hit_rate": round(hits / n, 4),
        "mrr": round(mrr_sum / n, 4),
    }


def spike(directory: Path, combos: list[str] | None = None,
          min_pdfs: int = 10, top_k: int = 5) -> dict:
    candidate_combos = combos or list(COMBOS.keys())
    candidate_combos = [c for c in candidate_combos if c in COMBOS]
    if not candidate_combos:
        return {"error": "No valid combos for spike"}

    pdfs = [p for p in directory.glob("**/*.pdf") if p.is_file()]
    if len(pdfs) < min_pdfs:
        return {
            "error": f"Spike requires at least {min_pdfs} PDFs (found {len(pdfs)})",
            "directory": str(directory),
            "found_pdfs": len(pdfs),
        }

    results = []
    for combo in candidate_combos:
        _clear_combo_store(combo)
        ingest_summary = ingest_batch(directory, combo=combo, retries=2, recursive=True)
        metrics = _evaluate_combo(combo, top_k=top_k)
        results.append({
            "combo": combo,
            "ingest": {
                "total_files": ingest_summary.get("total_files", 0),
                "ingested": ingest_summary.get("ingested", 0),
                "dedup_skipped": ingest_summary.get("dedup_skipped", 0),
                "failed": ingest_summary.get("failed", 0),
            },
            "metrics": metrics,
        })

    ranked = sorted(
        results,
        key=lambda r: (r["metrics"].get("mrr", 0.0), r["metrics"].get("hit_rate", 0.0)),
        reverse=True,
    )
    winner = ranked[0]["combo"]
    _set_active_combo(winner)

    report = {
        "timestamp": time.time(),
        "directory": str(directory),
        "pdf_count": len(pdfs),
        "combos": results,
        "winner": winner,
    }
    _ensure_dirs()
    SPIKE_REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def _embedding_model_name(embedding_provider: str) -> str:
    provider = str(embedding_provider or "hash").strip().lower()
    if provider == "ollama_embeddings":
        return os.environ.get("MINIRAG_OLLAMA_EMBED_MODEL", "nomic-embed-text")
    if provider == "local_sentence_transformers":
        return os.environ.get("MINIRAG_SENTENCE_TRANSFORMER_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    return "hash-sha256"


def corpus_snapshot(name: str, combo: str | None = None) -> dict:
    name = str(name or "").strip()
    if not name:
        return {"error": "Missing snapshot name"}

    selected = combo or _active_combo()
    if selected not in COMBOS:
        return {"error": f"Unknown combo: {selected}"}
    spec = COMBOS[selected]

    with _meta_connect() as conn:
        doc_rows = conn.execute(
            "SELECT doc_id, sha256, source_path, title, size_bytes, mtime, ingested_at FROM docs WHERE combo = ? ORDER BY doc_id",
            (selected,),
        ).fetchall()

    docs = [
        {
            "doc_id": r[0],
            "sha256": r[1],
            "source_path": r[2],
            "title": r[3],
            "size_bytes": r[4],
            "mtime": r[5],
            "ingested_at": r[6],
        }
        for r in doc_rows
    ]
    if not docs:
        return {"error": f"No documents ingested for combo '{selected}'; nothing to snapshot"}

    manifest = {
        "name": name,
        "combo": selected,
        "embedding_provider": spec.get("embedding"),
        "embedding_model": _embedding_model_name(str(spec.get("embedding", "hash"))),
        "embedding_dim": spec.get("dim"),
        "chunking": spec.get("chunking"),
        "store": spec.get("store"),
        "created_at": time.time(),
        "doc_count": len(docs),
        "docs": docs,
    }

    corpus_dir = CORPORA_DIR / name
    corpus_dir.mkdir(parents=True, exist_ok=True)
    (corpus_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest


def _load_manifest(name: str) -> dict | None:
    path = CORPORA_DIR / name / "manifest.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _validate_snapshot(name: str, combo: str) -> dict | None:
    """Return an error result dict if the requested snapshot doesn't exist or was
    taken against a different combo than the one being queried; None if it's fine."""
    manifest = _load_manifest(name)
    if manifest is None:
        return {"chunk": f"Unknown RAG snapshot: {name}", "source": "system", "score": 0.0, "covered": False}
    if manifest.get("combo") != combo:
        return {
            "chunk": f"Snapshot '{name}' was taken against combo '{manifest.get('combo')}', not '{combo}'",
            "source": "system",
            "score": 0.0,
            "covered": False,
        }
    return None


def benchmark(dataset_path: Path | None, top_k: int = 5, combo: str | None = None) -> dict:
    selected = combo or _active_combo()
    path = dataset_path or DEFAULT_BENCHMARK_FILE
    if not path.exists():
        return {"error": f"Benchmark dataset not found: {path}"}

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return {"error": "Benchmark dataset must be a JSON list"}

    retrieval_hits = 0
    term_hits = 0
    cases = 0
    details = []

    for item in data:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question", "")).strip()
        if not q:
            continue
        expected_sources = [str(s).lower() for s in item.get("expected_sources", [])]
        must_terms = [str(t).lower() for t in item.get("must_terms", [])]

        results = query(q, top_k=top_k, combo=selected)
        joined_sources = " ".join(str(r.get("source", "")).lower() for r in results)
        joined_chunks = " ".join(str(r.get("chunk", "")).lower() for r in results)

        source_hit = (not expected_sources) or any(s in joined_sources for s in expected_sources)
        terms_hit = (not must_terms) or all(t in joined_chunks for t in must_terms)

        if source_hit:
            retrieval_hits += 1
        if terms_hit:
            term_hits += 1
        cases += 1

        details.append(
            {
                "question": q,
                "source_hit": source_hit,
                "terms_hit": terms_hit,
                "top_source": results[0].get("source") if results else None,
                "top_score": results[0].get("score") if results else 0.0,
            }
        )

    if cases == 0:
        return {"error": "No valid benchmark cases found"}

    retrieval_score = retrieval_hits / cases
    terms_score = term_hits / cases
    final_score = 0.7 * retrieval_score + 0.3 * terms_score
    return {
        "dataset": str(path),
        "combo": selected,
        "cases": cases,
        "retrieval_hit_rate": round(retrieval_score, 4),
        "terms_hit_rate": round(terms_score, 4),
        "final_score": round(final_score, 4),
        "details": details,
    }


def status() -> dict:
    active = _active_combo()
    combos = {}
    for combo, spec in COMBOS.items():
        rows = _load_rows(combo)
        combos[combo] = {
            "chunks": len(rows),
            "embedding": spec.get("embedding"),
            "embedding_model": _embedding_model_name(str(spec.get("embedding", "hash"))),
            "store": spec.get("store"),
            "chunking": spec.get("chunking"),
        }
    return {
        "version": VERSION,
        "active_combo": active,
        "combos": combos,
        "spike_report": str(SPIKE_REPORT_FILE) if SPIKE_REPORT_FILE.exists() else None,
    }


def _get_arg(args: list[str], flag: str, default: Any = None) -> Any:
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def main() -> None:
    _ensure_dirs()
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"minirag {VERSION} (ToneClaw local)")
        sys.exit(0)

    cmd = args[0]

    if cmd == "status":
        print(json.dumps(status()))
        sys.exit(0)

    if cmd == "set-active":
        combo = _get_arg(args, "--combo", "")
        if not combo:
            print(json.dumps({"error": "Missing --combo"}))
            sys.exit(1)
        print(json.dumps(_set_active_combo(combo)))
        sys.exit(0)

    if cmd == "query":
        text = _get_arg(args, "--text", "")
        top_k = int(_get_arg(args, "--top-k", "5"))
        combo = _get_arg(args, "--combo")
        rerank = _get_arg(args, "--rerank")
        snapshot = _get_arg(args, "--snapshot")
        print(json.dumps(query(text, top_k, combo, rerank=rerank, snapshot=snapshot), ensure_ascii=False))
        sys.exit(0)

    if cmd == "ingest":
        source = _get_arg(args, "--source", "")
        combo = _get_arg(args, "--combo", _active_combo())
        if not source:
            print(json.dumps({"error": "Missing --source"}))
            sys.exit(1)
        print(json.dumps(ingest_file(Path(source), combo), ensure_ascii=False))
        sys.exit(0)

    if cmd == "ingest-batch":
        directory = _get_arg(args, "--dir", "")
        combo = _get_arg(args, "--combo", _active_combo())
        retries = int(_get_arg(args, "--retries", "2"))
        recursive = "--no-recursive" not in args
        if not directory:
            print(json.dumps({"error": "Missing --dir"}))
            sys.exit(1)
        print(json.dumps(ingest_batch(Path(directory), combo, retries=retries, recursive=recursive), ensure_ascii=False))
        sys.exit(0)

    if cmd == "spike":
        directory = _get_arg(args, "--dir", "")
        combos_raw = _get_arg(args, "--combos", "")
        top_k = int(_get_arg(args, "--top-k", "5"))
        if not directory:
            print(json.dumps({"error": "Missing --dir"}))
            sys.exit(1)
        combos = [c.strip() for c in combos_raw.split(",") if c.strip()] if combos_raw else None
        print(json.dumps(spike(Path(directory), combos=combos, top_k=top_k), ensure_ascii=False))
        sys.exit(0)

    if cmd == "benchmark":
        dataset = _get_arg(args, "--dataset")
        top_k = int(_get_arg(args, "--top-k", "5"))
        combo = _get_arg(args, "--combo")
        ds_path = Path(dataset) if dataset else None
        print(json.dumps(benchmark(ds_path, top_k=top_k, combo=combo), ensure_ascii=False))
        sys.exit(0)

    if cmd == "corpus":
        sub = args[1] if len(args) > 1 else ""
        if sub == "snapshot":
            name = _get_arg(args, "--name", "")
            combo = _get_arg(args, "--combo")
            if not name:
                print(json.dumps({"error": "Missing --name"}))
                sys.exit(1)
            print(json.dumps(corpus_snapshot(name, combo=combo), ensure_ascii=False))
            sys.exit(0)
        if sub == "show":
            name = _get_arg(args, "--name", "")
            manifest = _load_manifest(name) if name else None
            print(json.dumps(manifest if manifest is not None else {"error": f"Unknown snapshot: {name}"}, ensure_ascii=False))
            sys.exit(0 if manifest is not None else 1)
        print(json.dumps({"error": f"Unknown corpus subcommand: {sub}"}))
        sys.exit(1)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
