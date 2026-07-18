"""sourceclaw_core.fetcher - polite, safe HTTP for the sourceclaw pipeline (section 9.13).

- SSRF guard: mirrors picoclaw's `_is_fetch_url_allowed` (scheme + private/loopback
  hostname blocklist) so sourceclaw never fetches internal network targets.
- robots.txt: cached per-origin decision, best-effort (unreachable robots.txt
  defaults to allow, matching how most polite crawlers behave).
- Rate limiting: token-bucket-lite, one request per domain per `RATE_LIMIT_SECONDS`
  by default, configurable via SOURCECLAW_RATE_LIMIT_SECONDS.
- HTTP cache: ETag/Last-Modified conditional GET, body cached under agent/sources/cache.
- Backoff: exponential retry on 429/5xx, capped attempts.

Tests monkeypatch `urllib.request.urlopen` directly (same convention as bibmatrix.py
and minirag.py) and `fetcher._sleep` to avoid real waits.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.robotparser import RobotFileParser

from . import db

DEFAULT_TIMEOUT = 20
MAX_RETRIES = 3
RATE_LIMIT_SECONDS = float(os.environ.get("SOURCECLAW_RATE_LIMIT_SECONDS", "1.0"))
ROBOTS_CACHE_TTL_SECONDS = 24 * 3600
DEFAULT_MAX_BYTES = 20_000_000

CONTACT_EMAIL = os.environ.get("SOURCECLAW_CONTACT_EMAIL", "")


def _user_agent() -> str:
    ua = "ToneClaw-sourceclaw/0.1 (+academic source discovery)"
    if CONTACT_EMAIL:
        ua += f" (mailto:{CONTACT_EMAIL})"
    return ua


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


# --- SSRF / private-network guard -------------------------------------------------

_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
_PRIVATE_IP_RE = re.compile(r"^(10|127|169\.254|192\.168)\.")
_PRIVATE_IP_172_RE = re.compile(r"^172\.(1[6-9]|2\d|3[0-1])\.")


def is_url_allowed(url: str) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False, "Only http and https URLs are allowed"
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False, "URL is missing a hostname"
    if hostname in _BLOCKED_HOSTS or hostname.endswith(".local"):
        return False, "Local and private fetch targets are blocked"
    if _PRIVATE_IP_RE.match(hostname) or _PRIVATE_IP_172_RE.match(hostname):
        return False, "Private network fetch targets are blocked"
    return True, ""


# --- robots.txt ---------------------------------------------------------------

_robots_cache: dict[str, tuple[RobotFileParser | None, float]] = {}


def _origin(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def is_allowed_by_robots(url: str, timeout: int = 10) -> bool:
    origin = _origin(url)
    cached = _robots_cache.get(origin)
    now = time.time()
    if cached is not None and now - cached[1] < ROBOTS_CACHE_TTL_SECONDS:
        parser = cached[0]
        return True if parser is None else parser.can_fetch(_user_agent(), url)

    parser = RobotFileParser()
    parser.set_url(origin + "/robots.txt")
    try:
        request = urllib.request.Request(origin + "/robots.txt", headers={"User-Agent": _user_agent()})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        parser.parse(body.splitlines())
        _robots_cache[origin] = (parser, now)
        return parser.can_fetch(_user_agent(), url)
    except Exception:
        # robots.txt unreachable (offline, 404, timeout) — default to allow, but
        # do not cache a permissive result for as long as a real fetch.
        _robots_cache[origin] = (None, now - ROBOTS_CACHE_TTL_SECONDS + 300)
        return True


# --- rate limiting --------------------------------------------------------------

_last_request_at: dict[str, float] = {}


def seconds_until_allowed(host: str) -> float:
    last = _last_request_at.get(host)
    if last is None:
        return 0.0
    remaining = RATE_LIMIT_SECONDS - (time.time() - last)
    return max(0.0, remaining)


def _throttle(host: str) -> None:
    wait = seconds_until_allowed(host)
    if wait > 0:
        _sleep(wait)
    _last_request_at[host] = time.time()


# --- HTTP cache (ETag) ----------------------------------------------------------


def _cache_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _cache_paths(url: str) -> tuple[Path, Path]:
    key = _cache_key(url)
    return db.CACHE_DIR / f"{key}.meta.json", db.CACHE_DIR / f"{key}.body"


def _load_cache(url: str) -> dict | None:
    meta_path, body_path = _cache_paths(url)
    if not meta_path.exists() or not body_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    meta["body_path"] = body_path
    return meta


def _save_cache(url: str, headers: dict, body: bytes) -> None:
    db.ensure_dirs()
    meta_path, body_path = _cache_paths(url)
    meta = {
        "url": url,
        "etag": headers.get("ETag") or headers.get("etag"),
        "last_modified": headers.get("Last-Modified") or headers.get("last-modified"),
        "content_type": headers.get("Content-Type") or headers.get("content-type") or "",
        "cached_at": time.time(),
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    body_path.write_bytes(body)


# --- fetching --------------------------------------------------------------------


def api_get(url: str, headers: dict | None = None, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Fetch a JSON/metadata API endpoint: SSRF guard + rate limiting, no robots.txt
    (robots.txt targets crawlers, not programmatic API consumers) and no disk cache."""
    allowed, reason = is_url_allowed(url)
    if not allowed:
        return {"ok": False, "error": reason}

    host = (urllib.parse.urlparse(url).hostname or "").lower()
    request_headers = {"User-Agent": _user_agent(), **(headers or {})}

    last_error = ""
    for attempt in range(MAX_RETRIES):
        _throttle(host)
        request = urllib.request.Request(url, headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                return {
                    "ok": True,
                    "status": getattr(response, "status", 200),
                    "body": body,
                    "content_type": response.headers.get("content-type", ""),
                }
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}: {exc.reason}"
            if exc.code == 429 or exc.code >= 500:
                _sleep(2**attempt)
                continue
            return {"ok": False, "error": last_error, "status": exc.code}
        except Exception as exc:
            last_error = str(exc)
            _sleep(2**attempt)
            continue

    return {"ok": False, "error": last_error or "request failed"}


def fetch(
    url: str,
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout: int = DEFAULT_TIMEOUT,
    use_cache: bool = True,
    respect_robots: bool = True,
) -> dict:
    """Fetch a content URL (landing page or PDF) with the full safety stack:
    SSRF guard, robots.txt, per-domain rate limit, ETag cache, backoff on 429/5xx."""
    allowed, reason = is_url_allowed(url)
    if not allowed:
        return {"ok": False, "blocked_reason": "ssrf", "error": reason}

    if respect_robots and not is_allowed_by_robots(url, timeout=min(timeout, 10)):
        return {"ok": False, "blocked_reason": "robots", "error": "Disallowed by robots.txt"}

    host = (urllib.parse.urlparse(url).hostname or "").lower()
    cached = _load_cache(url) if use_cache else None
    headers = {"User-Agent": _user_agent()}
    if cached:
        if cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        if cached.get("last_modified"):
            headers["If-Modified-Since"] = cached["last_modified"]

    last_error = ""
    for attempt in range(MAX_RETRIES):
        _throttle(host)
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    return {"ok": False, "error": f"Response exceeds max_bytes={max_bytes}"}
                _save_cache(url, dict(response.headers), body)
                return {
                    "ok": True,
                    "status": getattr(response, "status", 200),
                    "cached": False,
                    "content": body,
                    "content_type": response.headers.get("content-type", ""),
                }
        except urllib.error.HTTPError as exc:
            if exc.code == 304 and cached:
                return {
                    "ok": True,
                    "status": 304,
                    "cached": True,
                    "content": cached["body_path"].read_bytes(),
                    "content_type": cached.get("content_type", ""),
                }
            last_error = f"HTTP {exc.code}: {exc.reason}"
            if exc.code == 429:
                return {"ok": False, "blocked_reason": "rate_limited", "error": last_error, "status": exc.code}
            if exc.code >= 500:
                _sleep(2**attempt)
                continue
            return {"ok": False, "error": last_error, "status": exc.code}
        except Exception as exc:
            last_error = str(exc)
            _sleep(2**attempt)
            continue

    return {"ok": False, "error": last_error or "request failed"}
