"""
sourceclaw.py - Academic source discovery core (WP-18): search connectors,
maintain a fetch/extract/dedup/score pipeline, and export approved sources.

CLI (JSON in, JSON out on stdout, one line):
  sourceclaw search --query <q> [--connectors crossref,openalex,arxiv] [--rows N]
                     [--contact <email>] [--fetch-oa]
  sourceclaw run --once [--limit N]
  sourceclaw status
  sourceclaw get --id <id>
  sourceclaw list [--status X] [--type X] [--doi X] [--search X] [--limit N] [--offset N]
  sourceclaw review --id <id> --decision approved|rejected [--note <text>]
  sourceclaw export --format bib|jsonl --output <path> [--status X] [--type X] [--ids id1,id2]
  sourceclaw export --to-minirag --combo <combo> --snapshot <name>
  sourceclaw dedup report
  sourceclaw searches list [--limit N]
  sourceclaw searches run --id <id> [--rows N] [--contact <email>] [--fetch-oa]
  sourceclaw searches schedule --id <id> [--value <text>]
  sourceclaw patents search --query <q> [--connectors patentsview] [--rows N]
                             [--cpc <classification>] [--api-key <key>]
  sourceclaw feeds run [--limit N] [--feed <name>]
  sourceclaw feeds list
"""
import sys
import os
import json
import time
import uuid
import hashlib
from pathlib import Path

# On Windows, sys.stdout.encoding is the legacy system codepage (e.g. cp1252),
# not UTF-8, even though every command here prints json.dumps(..., ensure_ascii=False).
# Found live during WP-20 validation: a real RSS feed (ANVISA's, a shipped seed
# feed) has correct UTF-8 data all the way through Python, but printing it
# without this reconfigure silently mangled every accented character on its
# way to stdout - the data was never actually wrong, only how it left the
# process. try/except so this never breaks non-standard stdout replacements
# (e.g. test harnesses) that don't support reconfigure().
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sourceclaw_core import db, registry, queue, fetcher, dedup, score, export, feeds  # noqa: E402
from sourceclaw_core.connectors import crossref, openalex, arxiv, unpaywall, patentsview  # noqa: E402
from sourceclaw_core.extract import pdf as pdf_extract  # noqa: E402

VERSION = "0.1.0"

CONNECTOR_SEARCH = {
    "crossref": lambda q, rows, contact: crossref.search(q, rows=rows, contact_email=contact),
    "openalex": lambda q, rows, contact: openalex.search(q, rows=rows, contact_email=contact),
    "arxiv": lambda q, rows, contact: arxiv.search(q, rows=rows),
}

DEFAULT_CONNECTORS = ["crossref", "openalex", "arxiv"]

# WP-19: EPO OPS is deliberately not wired up here (see docs/PLANO..., WP-19 risk
# note: "comecar so com PatentsView se necessario" - EPO's OAuth2 credentialing
# plus its complex nested XML/JSON response were never validated against a real
# key/sandbox, so it stays a documented gap rather than an unverified connector).
PATENT_CONNECTOR_SEARCH = {
    "patentsview": lambda q, rows, cpc, api_key: patentsview.search(q, rows=rows, cpc=cpc, api_key=api_key),
}

DEFAULT_PATENT_CONNECTORS = ["patentsview"]
PATENT_PIPELINE_LIMIT = 50
FEEDS_PIPELINE_LIMIT = 50


def _run_search_connectors(query: str, connectors: list[str], rows: int, contact: str | None, fetch_oa: bool) -> dict:
    """Query the given connectors and upsert results into the registry. Shared by
    a fresh `search` call and by re-running a saved search (`searches run`) -
    neither owns the `searches` table bookkeeping, callers do that."""
    contact = contact or fetcher.CONTACT_EMAIL
    per_connector: dict[str, dict] = {}
    inserted = 0
    merged = 0
    queued = 0

    for name in connectors:
        runner = CONNECTOR_SEARCH.get(name)
        if runner is None:
            per_connector[name] = {"error": f"Unknown connector: {name}"}
            continue
        result = runner(query, rows, contact)
        if "error" in result:
            per_connector[name] = {"error": result["error"]}
            continue
        candidates = result.get("results", [])
        per_connector[name] = {"found": len(candidates)}
        for candidate in candidates:
            source = registry.upsert_source(candidate, connector=name)
            if source.get("_merged"):
                merged += 1
            else:
                inserted += 1

            if fetch_oa and source.get("status") == "discovered":
                # arXiv is itself the OA host: use its own pdf link, no Unpaywall hop needed.
                pdf_url = candidate.get("pdf_url") or ""
                if not pdf_url and source.get("doi"):
                    oa = unpaywall.lookup(source["doi"], contact or "")
                    pdf_url = oa.get("pdf_url") or ""
                if pdf_url:
                    queue.enqueue(source["id"], pdf_url)
                    registry.set_status(source["id"], "queued")
                    queued += 1

    return {
        "query": query,
        "connectors": per_connector,
        "inserted": inserted,
        "merged": merged,
        "queued": queued,
    }


def cmd_search(query: str, connectors: list[str], rows: int, contact: str | None, fetch_oa: bool) -> dict:
    search_id = uuid.uuid4().hex[:16]
    now = time.time()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO searches(id, query, connectors_json, created_at, schedule, last_run_at) "
            "VALUES (?, ?, ?, ?, NULL, ?)",
            (search_id, query, json.dumps(connectors), now, now),
        )
        conn.commit()

    summary = _run_search_connectors(query, connectors, rows, contact, fetch_oa)
    summary["search_id"] = search_id
    return summary


def cmd_run_saved_search(search_id: str, rows: int, contact: str | None, fetch_oa: bool) -> dict:
    saved = registry.get_search(search_id)
    if "error" in saved:
        return saved
    summary = _run_search_connectors(saved["query"], saved["connectors"], rows, contact, fetch_oa)
    registry.touch_search(search_id, time.time())
    summary["search_id"] = search_id
    return summary


def cmd_patents_search(
    query: str, connectors: list[str], rows: int, cpc: str | None, api_key: str | None
) -> dict:
    """WP-19: patent identity differs from an article (number/family/claims, no
    DOI), and patent metadata arrives complete from the search API itself - so
    unlike `cmd_search`, patents skip the fetch/extract stages entirely and are
    advanced straight to 'extracted' so the existing family-dedup cascade
    (WP-21's `dedup.run_dedup_pass`) and `score.run_score_pass` can act on them."""
    per_connector: dict[str, dict] = {}
    inserted = 0
    merged = 0
    advanced = 0

    for name in connectors:
        runner = PATENT_CONNECTOR_SEARCH.get(name)
        if runner is None:
            per_connector[name] = {"error": f"Unknown connector: {name}"}
            continue
        result = runner(query, rows, cpc, api_key)
        if "error" in result:
            per_connector[name] = {"error": result["error"]}
            continue
        candidates = result.get("results", [])
        per_connector[name] = {"found": len(candidates)}
        for candidate in candidates:
            source = registry.upsert_source(candidate, connector=name)
            if source.get("_merged"):
                merged += 1
                continue
            inserted += 1
            for status in ("queued", "fetched", "extracted"):
                registry.set_status(source["id"], status)
            advanced += 1

    dedup_summary = dedup.run_dedup_pass(limit=PATENT_PIPELINE_LIMIT)
    score_summary = score.run_score_pass(limit=PATENT_PIPELINE_LIMIT)

    return {
        "query": query,
        "connectors": per_connector,
        "inserted": inserted,
        "merged": merged,
        "advanced": advanced,
        "dedup": dedup_summary,
        "score": score_summary,
    }


def cmd_feeds_run(limit: int, feed_filter: str | None) -> dict:
    """WP-20: like `cmd_patents_search`, feed items arrive with usable metadata
    directly (RSS summary, or a readability-extracted static page) so
    `feeds.run_all_feeds` advances everything it inserts straight through
    queued->fetched->extracted itself; this just loads the config and reuses
    the same dedup/score pass every other pipeline reuses."""
    config = feeds.load_feeds_config()
    if "error" in config:
        return config

    summary = feeds.run_all_feeds(config, limit=limit, feed_filter=feed_filter)
    if summary["inserted"] > 0:
        summary["dedup"] = dedup.run_dedup_pass(limit=FEEDS_PIPELINE_LIMIT)
        summary["score"] = score.run_score_pass(limit=FEEDS_PIPELINE_LIMIT)
    else:
        summary["dedup"] = {"processed": 0, "marked_duplicate": 0, "preprint_links": 0, "near_dup_suggestions": 0}
        summary["score"] = {"processed": 0}
    return summary


def _fetch_stage(limit: int) -> dict:
    done = 0
    blocked = 0
    failed = 0
    for item in queue.next_pending(limit=limit):
        queue.mark_fetching(item["id"])
        result = fetcher.fetch(item["url"])
        if not result.get("ok"):
            reason = result.get("blocked_reason")
            if reason == "robots":
                queue.mark_blocked_robots(item["id"])
                blocked += 1
                continue
            if reason == "rate_limited":
                queue.mark_rate_limited(item["id"], retry_after_seconds=60)
                continue
            after = queue.mark_failed(item["id"], result.get("error", "fetch failed"))
            if after.get("state") == "failed":
                registry.set_status(item["source_id"], "failed", note=result.get("error"))
                failed += 1
            continue

        content = result["content"]
        sha256 = hashlib.sha256(content).hexdigest()
        content_type = result.get("content_type", "")
        suffix = ".pdf" if "pdf" in content_type or item["url"].lower().endswith(".pdf") else ".html"
        db.ensure_dirs()
        raw_path = db.RAW_DIR / f"{sha256}{suffix}"
        raw_path.write_bytes(content)

        registry.update_fields(
            item["source_id"],
            raw_path=str(raw_path),
            content_sha256=sha256,
            access_date=time.time(),
        )
        source = registry.get_source(item["source_id"])
        if source.get("status") in ("discovered", "queued"):
            registry.set_status(item["source_id"], "fetched")
        queue.mark_done(item["id"])
        done += 1

    return {"fetched": done, "blocked_robots": blocked, "failed": failed}


def _extract_stage(limit: int) -> dict:
    extracted = 0
    sources = registry.list_sources(status="fetched", limit=limit)
    for source in sources:
        raw_path = source.get("raw_path")
        if not raw_path or not Path(raw_path).exists():
            registry.set_status(source["id"], "failed", note="raw_path missing at extract time")
            continue
        path = Path(raw_path)
        if path.suffix.lower() == ".pdf":
            result = pdf_extract.extract_text(path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            result = {
                "text": text,
                "pages": 1,
                "extractor": "html_raw",
                "confidence": 0.5,
                "warnings": [],
                "content_sha256": source.get("content_sha256"),
            }

        db.ensure_dirs()
        text_path = db.TEXT_DIR / f"{source.get('content_sha256') or source['id']}.txt"
        text_path.write_text(result["text"], encoding="utf-8")

        registry.record_extraction(
            source["id"], result["extractor"], result["confidence"], result.get("pages"), result.get("warnings")
        )
        registry.update_fields(
            source["id"], text_path=str(text_path), pdf_fingerprint=result.get("pdf_fingerprint")
        )
        with db.connect() as conn:
            db.reindex_fts(conn, source["id"], source.get("title") or "", source.get("abstract") or "", result["text"])
            conn.commit()
        registry.set_status(source["id"], "extracted")
        extracted += 1

    return {"extracted": extracted}


def cmd_run_once(limit: int) -> dict:
    fetch_summary = _fetch_stage(limit)
    extract_summary = _extract_stage(limit)
    dedup_summary = dedup.run_dedup_pass(limit=limit)
    score_summary = score.run_score_pass(limit=limit)
    return {
        "fetch": fetch_summary,
        "extract": extract_summary,
        "dedup": dedup_summary,
        "score": score_summary,
    }


def cmd_status() -> dict:
    with db.connect() as conn:
        rows = conn.execute("SELECT status, COUNT(*) FROM sources GROUP BY status").fetchall()
        fts_ok = db.fts_available(conn)
    # WP-20 risk note: "feeds mudam/morrem - status por feed no sourceclaw status
    # para detectar silencio". feeds_status is [] when feeds.yaml doesn't exist
    # (fresh install/test isolation), never an error - status must not fail just
    # because the user hasn't set up feeds yet.
    feeds_summary = feeds.list_feed_status()
    return {
        "sources_by_status": dict(rows),
        "queue_by_state": queue.counts_by_state(),
        "fts_available": fts_ok,
        "version": VERSION,
        "feeds": feeds_summary.get("feeds", []),
    }


def _get_arg(args: list[str], flag: str, default=None):
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def main() -> None:
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"sourceclaw {VERSION} (ToneClaw local)")
        sys.exit(0)

    cmd = args[0]

    try:
        if cmd == "search":
            query = _get_arg(args, "--query", "")
            if not query:
                print(json.dumps({"error": "Missing --query"}))
                sys.exit(1)
            connectors_raw = _get_arg(args, "--connectors", ",".join(DEFAULT_CONNECTORS))
            connectors = [c.strip() for c in connectors_raw.split(",") if c.strip()]
            rows = int(_get_arg(args, "--rows", "20"))
            contact = _get_arg(args, "--contact")
            fetch_oa = "--fetch-oa" in args
            print(json.dumps(cmd_search(query, connectors, rows, contact, fetch_oa), ensure_ascii=False))
            sys.exit(0)

        if cmd == "run":
            limit = int(_get_arg(args, "--limit", "20"))
            print(json.dumps(cmd_run_once(limit), ensure_ascii=False))
            sys.exit(0)

        if cmd == "status":
            print(json.dumps(cmd_status(), ensure_ascii=False))
            sys.exit(0)

        if cmd == "get":
            source_id = _get_arg(args, "--id", "")
            if not source_id:
                print(json.dumps({"error": "Missing --id"}))
                sys.exit(1)
            print(json.dumps(registry.get_source(source_id), ensure_ascii=False))
            sys.exit(0)

        if cmd == "list":
            status = _get_arg(args, "--status")
            source_type = _get_arg(args, "--type")
            doi = _get_arg(args, "--doi")
            search = _get_arg(args, "--search")
            limit = int(_get_arg(args, "--limit", "50"))
            offset = int(_get_arg(args, "--offset", "0"))
            items = registry.list_sources(
                status=status, source_type=source_type, doi=doi, search=search, limit=limit, offset=offset
            )
            total = registry.count_sources(status=status, source_type=source_type, doi=doi, search=search)
            print(json.dumps({"items": items, "total": total, "limit": limit, "offset": offset}, ensure_ascii=False))
            sys.exit(0)

        if cmd == "review":
            source_id = _get_arg(args, "--id", "")
            decision = _get_arg(args, "--decision", "")
            note = _get_arg(args, "--note")
            if not source_id or decision not in ("approved", "rejected"):
                print(json.dumps({"error": "Requires --id and --decision approved|rejected"}))
                sys.exit(1)
            result = registry.set_status(source_id, decision, note=note)
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(0 if "error" not in result else 1)

        if cmd == "export":
            if "--to-minirag" in args:
                combo = _get_arg(args, "--combo", "")
                snapshot_name = _get_arg(args, "--snapshot", "")
                if not combo or not snapshot_name:
                    print(json.dumps({"error": "Requires --combo and --snapshot with --to-minirag"}))
                    sys.exit(1)
                result = export.handoff_to_minirag(combo, snapshot_name)
                print(json.dumps(result, ensure_ascii=False))
                sys.exit(0 if "error" not in result else 1)

            fmt = _get_arg(args, "--format", "bib")
            output = _get_arg(args, "--output", "")
            ids_raw = _get_arg(args, "--ids", "")
            ids = [i.strip() for i in ids_raw.split(",") if i.strip()] if ids_raw else None
            if not output:
                print(json.dumps({"error": "Missing --output"}))
                sys.exit(1)
            result = export.export_sources(
                fmt,
                Path(output),
                status=_get_arg(args, "--status", "approved"),
                ids=ids,
                source_type=_get_arg(args, "--type"),
            )
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(0 if "error" not in result else 1)

        if cmd == "dedup":
            sub = args[1] if len(args) > 1 else ""
            if sub == "report":
                print(json.dumps(dedup.report(), ensure_ascii=False))
                sys.exit(0)
            print(json.dumps({"error": f"Unknown dedup subcommand: {sub}"}))
            sys.exit(1)

        if cmd == "searches":
            sub = args[1] if len(args) > 1 else ""

            if sub == "list":
                limit = int(_get_arg(args, "--limit", "50"))
                print(json.dumps(registry.list_searches(limit=limit), ensure_ascii=False))
                sys.exit(0)

            if sub == "run":
                search_id = _get_arg(args, "--id", "")
                if not search_id:
                    print(json.dumps({"error": "Missing --id"}))
                    sys.exit(1)
                rows = int(_get_arg(args, "--rows", "20"))
                contact = _get_arg(args, "--contact")
                fetch_oa = "--fetch-oa" in args
                result = cmd_run_saved_search(search_id, rows, contact, fetch_oa)
                print(json.dumps(result, ensure_ascii=False))
                sys.exit(0 if "error" not in result else 1)

            if sub == "schedule":
                search_id = _get_arg(args, "--id", "")
                if not search_id:
                    print(json.dumps({"error": "Missing --id"}))
                    sys.exit(1)
                value = _get_arg(args, "--value", "")
                result = registry.set_search_schedule(search_id, value or None)
                print(json.dumps(result, ensure_ascii=False))
                sys.exit(0 if "error" not in result else 1)

            print(json.dumps({"error": f"Unknown searches subcommand: {sub}"}))
            sys.exit(1)

        if cmd == "patents":
            sub = args[1] if len(args) > 1 else ""

            if sub == "search":
                query = _get_arg(args, "--query", "")
                if not query:
                    print(json.dumps({"error": "Missing --query"}))
                    sys.exit(1)
                connectors_raw = _get_arg(args, "--connectors", ",".join(DEFAULT_PATENT_CONNECTORS))
                connectors = [c.strip() for c in connectors_raw.split(",") if c.strip()]
                rows = int(_get_arg(args, "--rows", "20"))
                cpc = _get_arg(args, "--cpc")
                api_key = _get_arg(args, "--api-key") or os.environ.get("SOURCECLAW_PATENTSVIEW_API_KEY")
                print(json.dumps(cmd_patents_search(query, connectors, rows, cpc, api_key), ensure_ascii=False))
                sys.exit(0)

            print(json.dumps({"error": f"Unknown patents subcommand: {sub}"}))
            sys.exit(1)

        if cmd == "feeds":
            sub = args[1] if len(args) > 1 else ""

            if sub == "run":
                limit = int(_get_arg(args, "--limit", "20"))
                feed_filter = _get_arg(args, "--feed")
                print(json.dumps(cmd_feeds_run(limit, feed_filter), ensure_ascii=False))
                sys.exit(0)

            if sub == "list":
                print(json.dumps(feeds.list_feed_status(), ensure_ascii=False))
                sys.exit(0)

            print(json.dumps({"error": f"Unknown feeds subcommand: {sub}"}))
            sys.exit(1)

    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
