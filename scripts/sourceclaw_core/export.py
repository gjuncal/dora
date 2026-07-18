"""sourceclaw_core.export - BibTeX/JSONL export for matrix/Zotero handoff (9.11),
plus the approved-sources -> MiniRAG corpus handoff (WP-21 step 3)."""
import json
import re
import sys
from pathlib import Path

from . import db, registry


def _bib_escape(text: str) -> str:
    text = str(text or "")
    text = text.replace("\\", r"\textbackslash{}")
    for ch in "%&#_${}":
        text = text.replace(ch, "\\" + ch)
    return text


def _citekey(source: dict, seen: dict) -> str:
    authors = json.loads(source.get("authors_json") or "[]")
    family = db.first_author_family(authors).capitalize() or "Unknown"
    year = str(source.get("year") or "nd")
    base = re.sub(r"[^A-Za-z0-9]", "", f"{family}{year}") or "Unknown"
    count = seen.get(base, 0)
    seen[base] = count + 1
    if count == 0:
        return base
    suffixes = "abcdefghijklmnopqrstuvwxyz"
    return f"{base}{suffixes[(count - 1) % len(suffixes)]}"


def _bib_entry_type(source: dict) -> str:
    if source.get("type") == "article" and source.get("venue"):
        return "article"
    return "misc"


def to_bibtex(sources: list[dict]) -> str:
    blocks = []
    seen: dict[str, int] = {}
    for source in sources:
        entry_type = _bib_entry_type(source)
        authors = json.loads(source.get("authors_json") or "[]")
        fields = {
            "author": _bib_escape(" and ".join(authors)),
            "title": _bib_escape(source.get("title") or ""),
            "year": str(source.get("year") or ""),
        }
        if entry_type == "article":
            fields["journal"] = _bib_escape(source.get("venue") or "")
        elif source.get("venue"):
            fields["howpublished"] = _bib_escape(source["venue"])
        if source.get("doi"):
            fields["doi"] = source["doi"]
            fields["url"] = f"https://doi.org/{source['doi']}"
        field_lines = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields.items() if value)
        blocks.append(f"@{entry_type}{{{_citekey(source, seen)},\n{field_lines}\n}}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


_JSONL_FIELDS = [
    "id", "type", "title", "abstract", "year", "doi", "url", "url_canonical",
    "authors_json", "venue", "language", "status", "trust_score", "relevance_score",
    "connector", "first_seen_at",
]


def to_jsonl(sources: list[dict]) -> str:
    lines = []
    for source in sources:
        row = {k: source.get(k) for k in _JSONL_FIELDS}
        row["authors"] = json.loads(row.pop("authors_json") or "[]")
        lines.append(json.dumps(row, ensure_ascii=False))
    return "\n".join(lines) + ("\n" if lines else "")


def export_sources(
    fmt: str,
    output: Path,
    status: str | None = "approved",
    ids: list[str] | None = None,
    source_type: str | None = None,
) -> dict:
    fmt = (fmt or "").strip().lower()
    if fmt not in ("bib", "jsonl"):
        return {"error": f"Unknown export format: {fmt}"}

    sources = registry.list_sources(status=status, source_type=source_type, limit=10_000)
    if ids:
        wanted = set(ids)
        sources = [s for s in sources if s["id"] in wanted]

    content = to_bibtex(sources) if fmt == "bib" else to_jsonl(sources)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    return {"written": True, "path": str(output), "format": fmt, "count": len(sources)}


def _import_minirag():
    """minirag.py is a sibling sidecar script (scripts/minirag.py), not a package
    sourceclaw_core depends on - import it lazily and only when the handoff is
    actually invoked, so sourceclaw stays usable without it otherwise."""
    scripts_dir = Path(__file__).resolve().parents[1]
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import minirag  # noqa: PLC0415

    return minirag


def handoff_to_minirag(combo: str, snapshot_name: str) -> dict:
    """WP-21 step 3: ingest every 'approved' source's extracted text into the
    MiniRAG corpus for `combo`, then (re)snapshot it as `snapshot_name` and verify
    the snapshot's manifest lists exactly those approved sources by content hash -
    the reproducible-corpus half of the acceptance criteria."""
    minirag = _import_minirag()

    sources = registry.list_sources(status="approved", limit=10_000)
    ingested, skipped, failed = [], [], []
    approved_by_sha: dict[str, str] = {}

    for source in sources:
        text_path = source.get("text_path")
        if not text_path or not Path(text_path).exists():
            failed.append({"id": source["id"], "error": "missing text_path"})
            continue
        path = Path(text_path)
        result = minirag.ingest_file(path, combo)
        if "error" in result:
            failed.append({"id": source["id"], "error": result["error"]})
            continue
        if result.get("status") == "dedup_skipped":
            skipped.append(source["id"])
        else:
            ingested.append(source["id"])
        approved_by_sha[minirag._doc_sha(path)] = source["id"]

    if not approved_by_sha:
        return {
            "error": "No approved source has extracted text to ingest",
            "ingested": ingested, "skipped_dedup": skipped, "failed": failed,
        }

    manifest = minirag.corpus_snapshot(snapshot_name, combo=combo)
    if "error" in manifest:
        return {"error": manifest["error"], "ingested": ingested, "skipped_dedup": skipped, "failed": failed}

    manifest_shas = {doc["sha256"] for doc in manifest.get("docs", [])}
    missing = [
        {"source_id": source_id, "sha256": sha}
        for sha, source_id in approved_by_sha.items() if sha not in manifest_shas
    ]

    return {
        "combo": combo,
        "snapshot": snapshot_name,
        "ingested": ingested,
        "skipped_dedup": skipped,
        "failed": failed,
        "doc_count": manifest.get("doc_count"),
        "approved_count": len(approved_by_sha),
        "missing_from_snapshot": missing,
    }
