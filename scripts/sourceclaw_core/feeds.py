"""sourceclaw_core.feeds - RSS/static-page feed orchestration (WP-20).

Reads `agent/sources/feeds.yaml` (a curated, human-editable allowlist of feeds
and static pages - see the WP-20 risk note: "feeds mudam/morrem", this file is
a starting suggestion, not a guaranteed-correct list), runs each feed through
the `rss`/`generic_http` connectors, and upserts new items into the registry
as regular sources (`type="news"` for RSS items, `type="official_doc"` for
monitored static pages - `score.py`'s existing type-based trust defaults
already rank news lower than official docs, so step 5 of the WP ("trust_score
menor por default para noticias") needed zero changes there).

No third-party YAML library: this module ships its own minimal parser for the
small `allowlist:`/`feeds:` subset it needs, mirroring the same hand-rolled
approach `picoclaw_core/providers/model_profiles.py` already uses for
`model-profiles.yaml` - PyYAML was never added as a dependency anywhere in
this codebase, and this WP doesn't need to be the first to add it just for a
short curated list.
"""
import hashlib
import os
import time
import urllib.parse
from pathlib import Path

from . import db, registry
from .connectors import generic_http, rss

FEED_KINDS = ("rss", "page")
DEFAULT_SILENCE_DAYS = 14


# --- minimal feeds.yaml parser ------------------------------------------------


def _scalar(raw: str):
    value = raw.strip()
    if value == "":
        return ""
    if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
        return value[1:-1]
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    if value.lower() in ("null", "~"):
        return None
    return value


def _strip_comment(line: str) -> str:
    # Comments must be full-line ("# ...") or preceded by whitespace (" # ..."),
    # so a literal '#' inside a URL fragment is never mistaken for one.
    return line.split(" #", 1)[0].rstrip()


def _parse_feeds_yaml(text: str) -> dict:
    allowlist: list[str] = []
    feeds: list[dict] = []
    section: str | None = None
    current_feed: dict | None = None

    for raw_line in text.splitlines():
        line = _strip_comment(raw_line)
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(line.lstrip(" "))

        if indent == 0:
            section = stripped[:-1] if stripped in ("allowlist:", "feeds:") else None
            current_feed = None
            continue

        if section == "allowlist" and stripped.startswith("- "):
            allowlist.append(str(_scalar(stripped[2:])))
            continue

        if section == "feeds" and stripped.startswith("- "):
            current_feed = {}
            feeds.append(current_feed)
            rest = stripped[2:]
            if ":" in rest:
                key, value = rest.split(":", 1)
                current_feed[key.strip()] = _scalar(value)
            continue

        if section == "feeds" and current_feed is not None and ":" in stripped:
            key, value = stripped.split(":", 1)
            current_feed[key.strip()] = _scalar(value)

    return {"allowlist": allowlist, "feeds": feeds}


def load_feeds_config(path: Path | None = None) -> dict:
    config_path = Path(path) if path else db.FEEDS_CONFIG_PATH
    if not config_path.exists():
        return {"allowlist": [], "feeds": []}
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"error": f"Could not read feeds config: {exc}"}

    parsed = _parse_feeds_yaml(text)
    for feed in parsed["feeds"]:
        feed.setdefault("enabled", True)
        if not feed.get("name") or not feed.get("url"):
            return {"error": f"Feed entry missing required 'name'/'url': {feed}"}
        if feed.get("kind") not in FEED_KINDS:
            return {
                "error": f"Feed '{feed.get('name')}' has unknown kind '{feed.get('kind')}' (expected rss|page)"
            }
    return parsed


# --- allowlist -----------------------------------------------------------------


def _host_allowed(hostname: str, allowlist: list[str]) -> bool:
    hostname = (hostname or "").lower()
    if not hostname:
        return False
    for entry in allowlist:
        entry = str(entry or "").lower().strip()
        if entry and (hostname == entry or hostname.endswith("." + entry)):
            return True
    return False


# --- run a single feed ----------------------------------------------------------


def _year_of(epoch: float | None) -> int | None:
    if not epoch:
        return None
    try:
        return time.gmtime(epoch).tm_year
    except (OverflowError, OSError, ValueError):
        return None


def _save_snapshot(content_sha256: str, raw_html: bytes, text: str) -> tuple[str, str]:
    db.ensure_dirs()
    raw_path = db.RAW_DIR / f"{content_sha256}.html"
    raw_path.write_bytes(raw_html)
    text_path = db.TEXT_DIR / f"{content_sha256}.txt"
    text_path.write_text(text, encoding="utf-8")
    return str(raw_path), str(text_path)


def _run_rss_feed(feed: dict, allowlist: list[str], limit: int) -> dict:
    fetched = rss.fetch_and_parse(feed["url"])
    if "error" in fetched:
        return {"inserted": 0, "skipped_existing": 0, "blocked": 0, "last_item_at": None, "error": fetched["error"]}

    inserted = 0
    skipped_existing = 0
    blocked = 0
    last_item_at: float | None = None

    for item in fetched["items"][:limit]:
        url = (item.get("url") or "").strip()
        if not url:
            continue
        host = urllib.parse.urlparse(url).hostname or ""
        if not _host_allowed(host, allowlist):
            blocked += 1
            continue
        if registry.get_source_by_url(url) is not None:
            skipped_existing += 1
            continue

        enriched = generic_http.fetch_page(url)
        text = item.get("summary") or ""
        raw_html = None
        content_sha = None
        extractor = "rss_summary"
        if "error" not in enriched and enriched.get("text"):
            text = enriched["text"]
            raw_html = enriched["raw_html"]
            content_sha = enriched["content_sha256"]
            extractor = enriched["extractor"]

        candidate = {
            "type": "news",
            "title": item.get("title") or enriched.get("title") or url,
            "abstract": text[:4000],
            "year": _year_of(item.get("published_at")),
            "url": url,
            "url_canonical": url,
            "venue": feed["name"],
            "authors": [],
            "license_note": f"via RSS feed '{feed['name']}' ({feed['url']})",
        }
        source = registry.upsert_source(candidate, connector=f"rss:{feed['name']}")
        if source.get("_merged"):
            skipped_existing += 1
            continue

        inserted += 1
        if item.get("published_at"):
            last_item_at = max(last_item_at or 0.0, item["published_at"])

        updates: dict = {}
        if raw_html is not None and content_sha is not None:
            raw_path, text_path = _save_snapshot(content_sha, raw_html, text)
            updates["raw_path"] = raw_path
            updates["content_sha256"] = content_sha
        else:
            text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            db.ensure_dirs()
            text_path = db.TEXT_DIR / f"{text_sha}.txt"
            text_path.write_text(text, encoding="utf-8")
        updates["text_path"] = str(text_path)
        registry.update_fields(source["id"], **updates)
        registry.record_extraction(source["id"], extractor, 0.6 if extractor != "rss_summary" else 0.3, None, [])

        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source["id"], status)

    return {
        "inserted": inserted,
        "skipped_existing": skipped_existing,
        "blocked": blocked,
        "last_item_at": last_item_at,
        "error": None,
    }


def _run_page_feed(feed: dict, allowlist: list[str], limit: int) -> dict:
    del limit  # a single static page is one item, not a paginated list
    host = urllib.parse.urlparse(feed["url"]).hostname or ""
    if not _host_allowed(host, allowlist):
        return {
            "inserted": 0,
            "skipped_existing": 0,
            "blocked": 1,
            "last_item_at": None,
            "error": "feed URL is not in the domain allowlist",
        }

    fetched = generic_http.fetch_page(feed["url"])
    if "error" in fetched:
        return {"inserted": 0, "skipped_existing": 0, "blocked": 0, "last_item_at": None, "error": fetched["error"]}

    if registry.get_source_by_content_sha(fetched["content_sha256"]) is not None:
        # Page unchanged since the last run - nothing new, not a "block".
        return {"inserted": 0, "skipped_existing": 1, "blocked": 0, "last_item_at": None, "error": None}

    candidate = {
        "type": "official_doc",
        "title": fetched["title"] or feed["name"],
        "abstract": fetched["text"][:4000],
        "year": None,
        "url": feed["url"],
        "url_canonical": feed["url"],
        "venue": feed["name"],
        "authors": [],
        "license_note": f"static page monitored via feeds.yaml ('{feed['name']}')",
    }
    source = registry.upsert_source(candidate, connector=f"page:{feed['name']}")
    if source.get("_merged"):
        return {"inserted": 0, "skipped_existing": 1, "blocked": 0, "last_item_at": None, "error": None}

    raw_path, text_path = _save_snapshot(fetched["content_sha256"], fetched["raw_html"], fetched["text"])
    registry.update_fields(
        source["id"], raw_path=raw_path, text_path=text_path, content_sha256=fetched["content_sha256"]
    )
    registry.record_extraction(source["id"], fetched["extractor"], 0.6, None, [])
    for status in ("queued", "fetched", "extracted"):
        registry.set_status(source["id"], status)

    return {"inserted": 1, "skipped_existing": 0, "blocked": 0, "last_item_at": time.time(), "error": None}


def run_feed(feed: dict, allowlist: list[str], limit: int) -> dict:
    kind = feed.get("kind")
    if kind == "rss":
        return _run_rss_feed(feed, allowlist, limit)
    if kind == "page":
        return _run_page_feed(feed, allowlist, limit)
    return {
        "inserted": 0,
        "skipped_existing": 0,
        "blocked": 0,
        "last_item_at": None,
        "error": f"Unknown feed kind: {kind}",
    }


def run_all_feeds(config: dict, limit: int = 20, feed_filter: str | None = None) -> dict:
    allowlist = config.get("allowlist", [])
    per_feed: dict[str, dict] = {}
    total_inserted = total_skipped = total_blocked = 0

    for feed in config.get("feeds", []):
        if not feed.get("enabled", True):
            continue
        if feed_filter and feed["name"] != feed_filter:
            continue

        result = run_feed(feed, allowlist, limit)
        per_feed[feed["name"]] = result
        total_inserted += result.get("inserted", 0)
        total_skipped += result.get("skipped_existing", 0)
        total_blocked += result.get("blocked", 0)
        registry.record_feed_run(feed["name"], result.get("inserted", 0), result.get("last_item_at"), result.get("error"))

    return {
        "feeds": per_feed,
        "inserted": total_inserted,
        "skipped_existing": total_skipped,
        "blocked_off_allowlist": total_blocked,
    }


# --- status / silence detection --------------------------------------------------


def list_feed_status(config: dict | None = None) -> dict:
    config = config if config is not None else load_feeds_config()
    if "error" in config:
        return config

    runs_by_name = {r["feed_name"]: r for r in registry.list_feed_runs()}
    silence_threshold = float(os.environ.get("SOURCECLAW_FEED_SILENCE_DAYS", str(DEFAULT_SILENCE_DAYS))) * 86400
    now = time.time()

    feeds_status = []
    for feed in config.get("feeds", []):
        run = runs_by_name.get(feed["name"], {})
        last_item_at = run.get("last_item_at")
        silent = last_item_at is None or (now - last_item_at) > silence_threshold
        feeds_status.append(
            {
                "name": feed["name"],
                "kind": feed.get("kind"),
                "url": feed.get("url"),
                "enabled": feed.get("enabled", True),
                "last_run_at": run.get("last_run_at"),
                "last_item_at": last_item_at,
                "last_new_items": run.get("last_new_items"),
                "last_error": run.get("last_error"),
                "silent": silent,
            }
        )
    return {"feeds": feeds_status}
