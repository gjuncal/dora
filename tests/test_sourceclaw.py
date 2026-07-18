import hashlib
import json
import pathlib
import sys
import time
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "sources"
sys.path.insert(0, str(ROOT / "scripts"))

from sourceclaw_core import db, registry, queue, fetcher, dedup, score, export, feeds  # noqa: E402
from sourceclaw_core.connectors import crossref, openalex, arxiv, unpaywall, patentsview, rss, generic_http  # noqa: E402
from sourceclaw_core.extract import html as html_extract  # noqa: E402
import sourceclaw  # noqa: E402
import minirag  # noqa: E402


def _isolated_db(monkeypatch, name: str) -> pathlib.Path:
    base = ROOT / "tmp" / f"sourceclaw_{name}_{uuid.uuid4().hex}"
    monkeypatch.setattr(db, "SOURCES_DIR", base)
    monkeypatch.setattr(db, "DB_PATH", base / "sources.db")
    monkeypatch.setattr(db, "RAW_DIR", base / "raw")
    monkeypatch.setattr(db, "TEXT_DIR", base / "text")
    monkeypatch.setattr(db, "CACHE_DIR", base / "cache")
    monkeypatch.setattr(db, "FEEDS_CONFIG_PATH", base / "feeds.yaml")
    fetcher._last_request_at.clear()
    fetcher._robots_cache.clear()
    monkeypatch.setattr(fetcher, "_sleep", lambda seconds: None)
    return base


def _write_feeds_yaml(text: str) -> None:
    db.FEEDS_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    db.FEEDS_CONFIG_PATH.write_text(text, encoding="utf-8")


class FakeResponse:
    def __init__(self, body: bytes, headers: dict | None = None, status: int = 200):
        self._body = body
        self.headers = headers or {}
        self.status = status

    def read(self, *_args):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeHeaders(dict):
    def get(self, key, default=None):
        return super().get(key.lower(), default) if key.lower() in self else default


# --- state machine / registry -----------------------------------------------------


def test_status_transition_rejects_invalid_jump(monkeypatch):
    _isolated_db(monkeypatch, "state_machine")
    source = registry.upsert_source({"title": "X", "doi": "10.1/abc", "year": 2020, "authors": ["A, B."]})
    result = registry.set_status(source["id"], "approved")
    assert "error" in result
    assert result["allowed"] == ["failed", "queued", "rejected"]


def test_status_transition_allows_valid_path(monkeypatch):
    _isolated_db(monkeypatch, "state_machine_valid")
    source = registry.upsert_source({"title": "X", "doi": "10.1/abc", "year": 2020})
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review"):
        source = registry.set_status(source["id"], status)
        assert "error" not in source, source
    approved = registry.set_status(source["id"], "approved")
    assert approved["status"] == "approved"


def test_approve_requires_doi_url_or_note(monkeypatch):
    _isolated_db(monkeypatch, "approve_gate")
    source = registry.upsert_source({"title": "No identifiers here"})
    assert not source.get("doi") and not source.get("url")
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review"):
        registry.set_status(source["id"], status)
    blocked = registry.set_status(source["id"], "approved")
    assert "error" in blocked
    approved = registry.set_status(source["id"], "approved", note="manually verified against printed copy")
    assert approved["status"] == "approved"


def test_upsert_merges_by_doi_across_connectors(monkeypatch):
    _isolated_db(monkeypatch, "merge_doi")
    first = registry.upsert_source(
        {"title": "PFOA adsorption on MXene", "doi": "10.1021/acs.est.0c01234", "year": 2023}, connector="crossref"
    )
    second = registry.upsert_source(
        {"title": "PFOA adsorption on MXene", "doi": "https://doi.org/10.1021/acs.est.0c01234", "year": 2023},
        connector="openalex",
    )
    assert first["id"] == second["id"]
    assert second["_merged"] is True
    assert len(registry.list_sources()) == 1


def test_upsert_merges_by_title_author_year_without_doi(monkeypatch):
    _isolated_db(monkeypatch, "merge_title")
    first = registry.upsert_source({"title": "A MOF-based approach to PFAS", "authors": ["Lima, P."], "year": 2022})
    second = registry.upsert_source({"title": "A MOF-based approach to PFAS", "authors": ["Lima, P."], "year": 2022})
    assert first["id"] == second["id"]
    assert len(registry.list_sources()) == 1


def test_upsert_does_not_merge_different_titles(monkeypatch):
    _isolated_db(monkeypatch, "no_merge")
    registry.upsert_source({"title": "Study A", "year": 2020})
    registry.upsert_source({"title": "Study B", "year": 2020})
    assert len(registry.list_sources()) == 2


# --- connectors (offline, fixtures) ------------------------------------------------


def test_crossref_search_normalizes_fixture(monkeypatch):
    payload = json.loads((FIXTURES / "crossref_search.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = crossref.search("PFOA adsorption MXene", rows=10, contact_email="me@example.com")
    assert "error" not in result
    results = result["results"]
    assert len(results) == 2
    assert results[0]["doi"] == "10.1021/acs.est.0c01234"
    assert results[0]["type"] == "article"
    assert "MXene adsorbents" in results[0]["abstract"]
    assert results[1]["type"] == "preprint"


def test_openalex_search_reconstructs_abstract(monkeypatch):
    payload = json.loads((FIXTURES / "openalex_search.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = openalex.search("PFOA MXene", rows=10, contact_email="me@example.com")
    results = result["results"]
    assert results[0]["doi"] == "10.1021/acs.est.0c01234"
    assert results[0]["abstract"] == "We study PFOA removal by MXene"
    assert results[1]["abstract"] == ""


def test_arxiv_search_parses_atom_and_pdf_link(monkeypatch):
    xml_bytes = (FIXTURES / "arxiv_search.xml").read_bytes()

    def fake_urlopen(req, timeout=None):
        return FakeResponse(xml_bytes)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = arxiv.search("PFAS defect MXene", rows=5)
    results = result["results"]
    assert len(results) == 1
    assert results[0]["type"] == "preprint"
    assert results[0]["year"] == 2023
    assert results[0]["pdf_url"] == "http://arxiv.org/pdf/2301.00001v1"
    assert results[0]["authors"] == ["C. Alves", "D. Reis"]


def test_unpaywall_lookup_mocked(monkeypatch):
    payload = json.loads((FIXTURES / "unpaywall_lookup.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = unpaywall.lookup("10.1021/acs.est.0c01234", "me@example.com")
    assert result["is_oa"] is True
    assert result["pdf_url"].endswith("pfoa-mxene.pdf")


def test_unpaywall_requires_contact_email():
    result = unpaywall.lookup("10.1021/acs.est.0c01234", "")
    assert "error" in result


def test_connector_network_failure_degrades_to_error(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = crossref.search("anything", contact_email="me@example.com")
    assert "error" in result


# --- fetcher: SSRF / robots / rate limit / cache -----------------------------------


def test_fetcher_blocks_private_ip(monkeypatch):
    _isolated_db(monkeypatch, "ssrf")
    result = fetcher.fetch("http://127.0.0.1/secret")
    assert result["ok"] is False
    assert result["blocked_reason"] == "ssrf"


def test_fetcher_blocks_non_http_scheme(monkeypatch):
    allowed, reason = fetcher.is_url_allowed("file:///etc/passwd")
    assert not allowed and reason


def test_fetcher_respects_robots_disallow(monkeypatch):
    _isolated_db(monkeypatch, "robots")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nDisallow: /\n")
        raise AssertionError("should not fetch content when robots disallows")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = fetcher.fetch("https://blocked.example.com/paper.pdf")
    assert result["ok"] is False
    assert result["blocked_reason"] == "robots"


def test_fetcher_allows_when_robots_unreachable(monkeypatch):
    _isolated_db(monkeypatch, "robots_offline")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            raise OSError("timeout")
        return FakeResponse(b"hello world", headers=FakeHeaders({"content-type": "text/plain"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = fetcher.fetch("https://open.example.com/page")
    assert result["ok"] is True
    assert result["content"] == b"hello world"


def test_fetcher_rate_limits_per_domain(monkeypatch):
    _isolated_db(monkeypatch, "rate_limit")
    fetcher._last_request_at["example.com"] = time.time()
    wait = fetcher.seconds_until_allowed("example.com")
    assert wait > 0
    assert fetcher.seconds_until_allowed("another-domain.example") == 0.0


def test_fetcher_etag_cache_returns_cached_body_on_304(monkeypatch):
    _isolated_db(monkeypatch, "etag_cache")
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeResponse(b"first body", headers=FakeHeaders({"etag": '"abc"', "content-type": "text/html"}))
        import urllib.error

        raise urllib.error.HTTPError(url, 304, "Not Modified", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    first = fetcher.fetch("https://cache.example.com/doc")
    assert first["ok"] and first["content"] == b"first body"
    second = fetcher.fetch("https://cache.example.com/doc")
    assert second["ok"] and second["cached"] is True
    assert second["content"] == b"first body"


def test_fetcher_backoff_retries_on_5xx_then_succeeds(monkeypatch):
    _isolated_db(monkeypatch, "backoff")
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        calls["n"] += 1
        if calls["n"] < 2:
            import urllib.error

            raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
        return FakeResponse(b"ok", headers=FakeHeaders({"content-type": "text/plain"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = fetcher.fetch("https://flaky.example.com/doc")
    assert result["ok"] is True
    assert result["content"] == b"ok"
    assert calls["n"] == 2


def test_fetcher_429_marks_rate_limited_not_retried_forever(monkeypatch):
    _isolated_db(monkeypatch, "rate_limited_status")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        import urllib.error

        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = fetcher.fetch("https://busy.example.com/doc")
    assert result["ok"] is False
    assert result["blocked_reason"] == "rate_limited"


# --- dedup / score / export --------------------------------------------------------


def _fake_clock(monkeypatch, start: float = 1_700_000_000.0):
    """registry.upsert_source/set_status stamp first_seen_at/updated_at via time.time(),
    whose resolution on some platforms is too coarse to reliably order two calls made
    back to back — force strictly increasing timestamps for ordering-sensitive tests."""
    state = {"t": start}

    def _next():
        state["t"] += 1.0
        return state["t"]

    monkeypatch.setattr(registry, "_now", _next)


def test_dedup_pass_marks_content_hash_duplicate_as_superseded(monkeypatch):
    _isolated_db(monkeypatch, "dedup_pass")
    _fake_clock(monkeypatch)
    older = registry.upsert_source({"title": "Preprint version", "doi": "10.1/older", "year": 2022})
    newer = registry.upsert_source({"title": "Published version", "doi": "10.1/newer", "year": 2023})

    for source_id in (older["id"], newer["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)
        registry.update_fields(source_id, content_sha256="deadbeef")

    result = dedup.run_dedup_pass()
    assert result["processed"] == 2
    assert result["marked_duplicate"] == 1

    canonical = registry.get_source(older["id"])
    duplicate = registry.get_source(newer["id"])
    assert canonical["status"] == "deduped"
    assert duplicate["status"] == "superseded"

    with db.connect() as conn:
        rows = conn.execute("SELECT canonical_id, duplicate_id, method FROM duplicates").fetchall()
    assert rows == [(older["id"], newer["id"], "content_hash")]


def test_dedup_pass_leaves_distinct_sources_alone(monkeypatch):
    _isolated_db(monkeypatch, "dedup_distinct")
    _fake_clock(monkeypatch)
    a = registry.upsert_source({"title": "Distinct A", "doi": "10.1/a", "year": 2020})
    b = registry.upsert_source({"title": "Distinct B", "doi": "10.1/b", "year": 2021})
    for source_id in (a["id"], b["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)

    result = dedup.run_dedup_pass()
    assert result["marked_duplicate"] == 0
    assert registry.get_source(a["id"])["status"] == "deduped"
    assert registry.get_source(b["id"])["status"] == "deduped"


def test_score_pass_computes_trust_and_relevance_and_advances_to_in_review(monkeypatch):
    _isolated_db(monkeypatch, "score_pass")
    source = registry.upsert_source(
        {
            "title": "PFOA adsorption on MXene",
            "abstract": "PFAS removal via MXene adsorption and DFT modeling",
            "doi": "10.1/x",
            "year": 2023,
            "venue": "Some Journal",
        },
        connector="crossref",
    )
    for status in ("queued", "fetched", "extracted", "deduped"):
        registry.set_status(source["id"], status)

    result = score.run_score_pass()
    assert result["processed"] == 1
    scored = registry.get_source(source["id"])
    assert scored["status"] == "in_review"
    assert scored["trust_score"] > 0.9
    assert scored["relevance_score"] > 0


def test_trust_score_ranks_article_above_news():
    article = score.trust_score({"type": "article", "doi": "x", "venue": "v", "connector": "crossref"})
    news = score.trust_score({"type": "news"})
    assert article > news


def test_approved_source_without_doi_url_blocked_even_after_scoring(monkeypatch):
    _isolated_db(monkeypatch, "approve_after_score")
    source = registry.upsert_source({"title": "Only a title, nothing else"})
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review"):
        registry.set_status(source["id"], status)
    blocked = registry.set_status(source["id"], "approved")
    assert "error" in blocked


def test_export_bibtex_and_jsonl(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, "export")
    source = registry.upsert_source(
        {"title": "PFOA adsorption on MXene", "doi": "10.1021/x", "year": 2023, "authors": ["Silva, J."], "venue": "EST"},
        connector="crossref",
    )
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review", "approved"):
        registry.set_status(source["id"], status)

    bib_path = tmp_path / "out.bib"
    result = export.export_sources("bib", bib_path, status="approved")
    assert result["written"] is True
    assert result["count"] == 1
    content = bib_path.read_text(encoding="utf-8")
    assert "@article{Silva2023" in content
    assert "doi = {10.1021/x}" in content

    jsonl_path = tmp_path / "out.jsonl"
    result = export.export_sources("jsonl", jsonl_path, status="approved")
    row = json.loads(jsonl_path.read_text(encoding="utf-8").strip())
    assert row["doi"] == "10.1021/x"
    assert row["authors"] == ["Silva, J."]


# --- WP-21: full identity cascade, preprint links, near-dup review, RAG handoff -----


def _dedup_pair_fixture(name: str) -> dict:
    data = json.loads((FIXTURES / "dedup_pairs.json").read_text(encoding="utf-8"))
    return data[name]


def test_upsert_merges_doi_exact_duplicate_fixture_pair(monkeypatch):
    """Real-world messiness (case + doi.org prefix) must still collapse to one row
    at insert time - WP-18 behavior, unaffected by WP-21's extra cascade steps."""
    _isolated_db(monkeypatch, "dedup_fixture_doi")
    pair = _dedup_pair_fixture("doi_exact_duplicate")
    a = registry.upsert_source(pair["a"], connector=pair["a"]["connector"])
    b = registry.upsert_source(pair["b"], connector=pair["b"]["connector"])
    assert a["id"] == b["id"]
    assert b["_merged"] is True


def test_dedup_pass_marks_patent_family_duplicate_as_superseded(monkeypatch):
    _isolated_db(monkeypatch, "dedup_patent")
    _fake_clock(monkeypatch)
    older = registry.upsert_source({"title": "Patent filing A", "type": "patent", "year": 2020})
    registry.update_fields(older["id"], patent_id="US10123456B2")
    newer = registry.upsert_source({"title": "Patent filing A re-published", "type": "patent", "year": 2021})
    registry.update_fields(newer["id"], patent_id="US-10123456-A1")

    for source_id in (older["id"], newer["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)

    result = dedup.run_dedup_pass()
    assert result["marked_duplicate"] == 1
    assert registry.get_source(older["id"])["status"] == "deduped"
    assert registry.get_source(newer["id"])["status"] == "superseded"

    with db.connect() as conn:
        rows = conn.execute(
            "SELECT canonical_id, method FROM duplicates WHERE duplicate_id = ?", (newer["id"],)
        ).fetchall()
    assert rows == [(older["id"], "patent_family")]


def test_dedup_pass_marks_pdf_fingerprint_duplicate_as_superseded(monkeypatch):
    _isolated_db(monkeypatch, "dedup_fingerprint")
    _fake_clock(monkeypatch)
    older = registry.upsert_source({"title": "Re-hosted copy A", "doi": "10.1/rehost-a", "year": 2021})
    newer = registry.upsert_source({"title": "Re-hosted copy B", "doi": "10.1/rehost-b", "year": 2022})
    for source_id in (older["id"], newer["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)
        registry.update_fields(source_id, pdf_fingerprint="fp-abc123")

    result = dedup.run_dedup_pass()
    assert result["marked_duplicate"] == 1
    assert registry.get_source(newer["id"])["status"] == "superseded"

    with db.connect() as conn:
        rows = conn.execute(
            "SELECT method FROM duplicates WHERE duplicate_id = ?", (newer["id"],)
        ).fetchall()
    assert rows == [("pdf_fingerprint",)]


def test_dedup_pass_near_dup_shingles_is_suggestion_never_auto_superseded(monkeypatch):
    _isolated_db(monkeypatch, "dedup_near_dup")
    _fake_clock(monkeypatch)
    pair = _dedup_pair_fixture("title_variant_near_dup")
    # Same title/author/year but two different DOIs: registry.py must NOT merge
    # these at insert time (that's reserved for the preprint/published case), so
    # they reach the dedup pass as distinct rows and fall through to near-dup.
    older = registry.upsert_source(pair["a"])
    newer = registry.upsert_source(pair["b"])
    assert older["id"] != newer["id"]
    for source_id in (older["id"], newer["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)

    result = dedup.run_dedup_pass()
    assert result["marked_duplicate"] == 0
    assert result["near_dup_suggestions"] == 1
    # suggestion only - both sources proceed normally, nothing auto-fused/superseded
    assert registry.get_source(older["id"])["status"] == "deduped"
    assert registry.get_source(newer["id"])["status"] == "deduped"

    with db.connect() as conn:
        rows = conn.execute(
            "SELECT canonical_id, method FROM duplicates WHERE duplicate_id = ?", (newer["id"],)
        ).fetchall()
    assert rows == [(older["id"], "near_dup_shingles")]

    report = dedup.report()
    assert report["by_method"]["near_dup_shingles"] == 1
    assert len(report["pending_human_review"]) == 1
    assert report["pending_human_review"][0]["duplicate_id"] == newer["id"]


def test_preprint_published_link_marks_preprint_superseded_not_merged(monkeypatch):
    _isolated_db(monkeypatch, "preprint_link")
    _fake_clock(monkeypatch)
    pair = _dedup_pair_fixture("preprint_published")
    preprint = registry.upsert_source(pair["preprint"])
    published = registry.upsert_source(pair["published"])
    # registry must NOT fuse two records sharing title/author/year but carrying
    # different DOIs - that's this WP's job to link, never to merge.
    assert preprint["id"] != published["id"]

    for source_id in (preprint["id"], published["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)

    result = dedup.run_dedup_pass()
    assert result["preprint_links"] == 1
    assert registry.get_source(preprint["id"])["status"] == "superseded"
    assert registry.get_source(published["id"])["status"] == "deduped"

    with db.connect() as conn:
        rows = conn.execute(
            "SELECT canonical_id, duplicate_id, method FROM duplicates WHERE duplicate_id = ?",
            (preprint["id"],),
        ).fetchall()
    assert rows == [(published["id"], preprint["id"], "preprint_of")]


def test_preprint_published_link_works_regardless_of_discovery_order(monkeypatch):
    _isolated_db(monkeypatch, "preprint_link_order")
    _fake_clock(monkeypatch)
    published = registry.upsert_source(
        {"title": "Reverse Order MXene Sorbent", "doi": "10.1021/acs.est.1c00002", "year": 2022, "authors": ["Costa, A."]}
    )
    preprint = registry.upsert_source(
        {"title": "Reverse Order MXene Sorbent", "doi": "10.48550/arXiv.2102.00002", "year": 2022, "authors": ["Costa, A."]}
    )
    for source_id in (published["id"], preprint["id"]):
        for status in ("queued", "fetched", "extracted"):
            registry.set_status(source_id, status)

    result = dedup.run_dedup_pass()
    assert result["preprint_links"] == 1
    assert registry.get_source(preprint["id"])["status"] == "superseded"
    assert registry.get_source(published["id"])["status"] == "deduped"


def test_dedup_report_empty_when_no_duplicates_recorded(monkeypatch):
    _isolated_db(monkeypatch, "dedup_report_empty")
    _fake_clock(monkeypatch)
    older = registry.upsert_source({"title": "Report base A", "doi": "10.1/rep-a", "year": 2020})
    newer = registry.upsert_source({"title": "Report base A", "doi": "10.1/rep-a", "year": 2020})
    assert older["id"] == newer["id"], "identical DOI must merge at insert time (WP-18), not create two rows"

    # sourceclaw.py wires `dedup report` to this same function - exercise it via
    # the module the CLI actually calls.
    report = sourceclaw.dedup.report()
    assert report["total"] == 0
    assert report["pending_human_review"] == []


def _isolated_minirag(monkeypatch, name: str):
    base = ROOT / "tmp" / f"minirag_{name}_{uuid.uuid4().hex}"
    rag_dir = base / "rag"
    monkeypatch.setattr(minirag, "RAG_DIR", rag_dir)
    monkeypatch.setattr(minirag, "INDEX_DIR", rag_dir / "indexes")
    monkeypatch.setattr(minirag, "ACTIVE_STACK_FILE", rag_dir / "active_stack.json")
    monkeypatch.setattr(minirag, "SPIKE_REPORT_FILE", rag_dir / "spike_report.json")
    monkeypatch.setattr(minirag, "META_DB", rag_dir / "metadata.db")
    monkeypatch.setattr(minirag, "CORPORA_DIR", base / "rag_corpora")
    return minirag


def test_handoff_to_minirag_ingests_approved_sources_and_snapshot_matches(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, "handoff")
    _isolated_minirag(monkeypatch, "handoff")

    source = registry.upsert_source(
        {"title": "PFOA MXene handoff test", "doi": "10.1/handoff-a", "year": 2023, "authors": ["Silva, J."]},
        connector="crossref",
    )
    text_path = tmp_path / "source.txt"
    text_path.write_text(
        "PFOA adsorption on MXene surfaces studied via DFT calculations and batch isotherms.",
        encoding="utf-8",
    )
    registry.update_fields(source["id"], text_path=str(text_path))
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review", "approved"):
        registry.set_status(source["id"], status)

    result = export.handoff_to_minirag("hash256_jsonl_paragraph", "wp21_handoff_test")
    assert "error" not in result, result
    assert result["ingested"] == [source["id"]]
    assert result["missing_from_snapshot"] == []
    assert result["doc_count"] == 1

    manifest = minirag._load_manifest("wp21_handoff_test")
    assert manifest is not None
    assert manifest["doc_count"] == 1
    assert manifest["combo"] == "hash256_jsonl_paragraph"


def test_handoff_to_minirag_flags_missing_text(monkeypatch):
    _isolated_db(monkeypatch, "handoff_missing")
    _isolated_minirag(monkeypatch, "handoff_missing")

    source = registry.upsert_source(
        {"title": "No text extracted yet", "doi": "10.1/handoff-missing", "year": 2023}
    )
    for status in ("queued", "fetched", "extracted", "deduped", "scored", "in_review", "approved"):
        registry.set_status(source["id"], status)

    result = export.handoff_to_minirag("hash256_jsonl_paragraph", "wp21_handoff_missing")
    assert result["error"]
    assert result["failed"] == [{"id": source["id"], "error": "missing text_path"}]


# --- queue backoff ------------------------------------------------------------------


def test_queue_backoff_then_terminal_failure(monkeypatch):
    _isolated_db(monkeypatch, "queue_backoff")
    source = registry.upsert_source({"title": "Needs fetch", "url": "https://example.com/a"})
    item = queue.enqueue(source["id"], "https://example.com/a.pdf")
    last = None
    for _ in range(db.MAX_QUEUE_ATTEMPTS):
        last = queue.mark_failed(item["id"], "boom")
    assert last["state"] == "failed"
    assert last["attempts"] == db.MAX_QUEUE_ATTEMPTS


def test_queue_enqueue_is_idempotent_for_pending_item(monkeypatch):
    _isolated_db(monkeypatch, "queue_idempotent")
    source = registry.upsert_source({"title": "Needs fetch 2"})
    first = queue.enqueue(source["id"], "https://example.com/b.pdf")
    second = queue.enqueue(source["id"], "https://example.com/b.pdf")
    assert first["id"] == second["id"]


# --- CLI-level integration: search -> run --once -----------------------------------


def test_cli_search_populates_sources_with_real_dois_and_states(monkeypatch):
    _isolated_db(monkeypatch, "cli_search")
    crossref_payload = json.loads((FIXTURES / "crossref_search.json").read_text(encoding="utf-8"))
    openalex_payload = json.loads((FIXTURES / "openalex_search.json").read_text(encoding="utf-8"))
    arxiv_bytes = (FIXTURES / "arxiv_search.xml").read_bytes()

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if "api.crossref.org" in url:
            return FakeResponse(json.dumps(crossref_payload).encode("utf-8"))
        if "api.openalex.org" in url:
            return FakeResponse(json.dumps(openalex_payload).encode("utf-8"))
        if "export.arxiv.org" in url:
            return FakeResponse(arxiv_bytes)
        raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    summary = sourceclaw.cmd_search(
        "PFOA adsorption MXene", ["crossref", "openalex", "arxiv"], rows=10, contact="me@example.com", fetch_oa=False
    )
    assert summary["connectors"]["crossref"]["found"] == 2
    assert summary["connectors"]["openalex"]["found"] == 2
    assert summary["connectors"]["arxiv"]["found"] == 1
    assert summary["inserted"] + summary["merged"] == 5
    # The Crossref and OpenAlex entries share a DOI -> collapse to one source.
    assert summary["merged"] >= 1

    sources = registry.list_sources()
    dois = {s["doi"] for s in sources if s["doi"]}
    assert "10.1021/acs.est.0c01234" in dois
    for s in sources:
        assert s["status"] == "discovered"


def test_cli_run_once_fetches_extracts_dedups_scores(monkeypatch):
    _isolated_db(monkeypatch, "cli_run_once")
    source = registry.upsert_source(
        {
            "title": "PFOA adsorption on MXene",
            "abstract": "PFAS MXene adsorption DFT study",
            "doi": "10.1021/acs.est.0c01234",
            "year": 2023,
            "venue": "EST",
        },
        connector="crossref",
    )
    registry.set_status(source["id"], "queued")
    queue.enqueue(source["id"], "https://repo.example.edu/paper.pdf")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        return FakeResponse(b"(This is extractable PDF-ish text content for the paper.)", headers=FakeHeaders({"content-type": "application/pdf"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    summary = sourceclaw.cmd_run_once(limit=10)
    assert summary["fetch"]["fetched"] == 1
    assert summary["extract"]["extracted"] == 1
    assert summary["dedup"]["processed"] == 1
    assert summary["score"]["processed"] == 1

    final = registry.get_source(source["id"])
    assert final["status"] == "in_review"
    assert final["trust_score"] > 0
    assert final["relevance_score"] > 0
    assert final["content_sha256"]
    assert pathlib.Path(final["raw_path"]).exists()
    assert pathlib.Path(final["text_path"]).exists()


def test_cli_status_reports_counts(monkeypatch):
    _isolated_db(monkeypatch, "cli_status")
    registry.upsert_source({"title": "A", "doi": "10.1/a"})
    registry.upsert_source({"title": "B", "doi": "10.1/b"})
    status = sourceclaw.cmd_status()
    assert status["sources_by_status"]["discovered"] == 2
    assert "pending" not in status["queue_by_state"] or status["queue_by_state"].get("pending", 0) == 0


# --- WP-22: pagination + saved searches (review UI backing) ------------------------


def test_list_sources_paginates_with_stable_total(monkeypatch):
    _isolated_db(monkeypatch, "pagination")
    _fake_clock(monkeypatch)
    for i in range(5):
        registry.upsert_source({"title": f"Paged item {i}", "doi": f"10.1/paged-{i}"})

    page1 = registry.list_sources(limit=2, offset=0)
    page2 = registry.list_sources(limit=2, offset=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert {s["id"] for s in page1}.isdisjoint({s["id"] for s in page2})
    assert registry.count_sources() == 5


def test_cli_list_command_returns_items_total_limit_offset(monkeypatch, capsys):
    _isolated_db(monkeypatch, "cli_list_paginated")
    for i in range(3):
        registry.upsert_source({"title": f"CLI paged {i}", "doi": f"10.1/cli-paged-{i}"})

    sys.argv = ["sourceclaw", "list", "--limit", "2", "--offset", "1"]
    with pytest.raises(SystemExit) as exc:
        sourceclaw.main()
    assert exc.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["total"] == 3
    assert out["limit"] == 2
    assert out["offset"] == 1
    assert len(out["items"]) == 2


def test_saved_search_recorded_and_listed(monkeypatch):
    _isolated_db(monkeypatch, "saved_search_list")

    def fake_urlopen(req, timeout=None):
        raise OSError("offline")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    summary = sourceclaw.cmd_search("PFAS MXene", ["crossref"], rows=5, contact="me@example.com", fetch_oa=False)
    assert summary["search_id"]

    saved = registry.list_searches()
    assert len(saved) == 1
    assert saved[0]["id"] == summary["search_id"]
    assert saved[0]["query"] == "PFAS MXene"
    assert saved[0]["connectors"] == ["crossref"]
    assert saved[0]["schedule"] is None


def test_run_saved_search_reuses_query_and_touches_last_run_at(monkeypatch):
    _isolated_db(monkeypatch, "saved_search_run")
    payload = json.loads((FIXTURES / "crossref_search.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    first = sourceclaw.cmd_search("PFOA adsorption MXene", ["crossref"], rows=10, contact="me@example.com", fetch_oa=False)
    original = registry.get_search(first["search_id"])

    result = sourceclaw.cmd_run_saved_search(first["search_id"], rows=10, contact="me@example.com", fetch_oa=False)
    assert "error" not in result
    assert result["connectors"]["crossref"]["found"] == 2

    updated = registry.get_search(first["search_id"])
    assert updated["last_run_at"] >= original["last_run_at"]


def test_run_saved_search_unknown_id_errors(monkeypatch):
    _isolated_db(monkeypatch, "saved_search_missing")
    result = sourceclaw.cmd_run_saved_search("does-not-exist", rows=10, contact=None, fetch_oa=False)
    assert "error" in result


def test_set_search_schedule_stores_and_clears(monkeypatch):
    _isolated_db(monkeypatch, "saved_search_schedule")

    def fake_urlopen(req, timeout=None):
        raise OSError("offline")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    summary = sourceclaw.cmd_search("PFAS schedule test", ["crossref"], rows=5, contact="me@example.com", fetch_oa=False)

    scheduled = registry.set_search_schedule(summary["search_id"], "weekly")
    assert scheduled["schedule"] == "weekly"

    cleared = registry.set_search_schedule(summary["search_id"], None)
    assert cleared["schedule"] is None

    missing = registry.set_search_schedule("nope", "weekly")
    assert "error" in missing


# --- WP-19: PatentsView connector + patent pipeline ---------------------------------


def test_patentsview_requires_api_key():
    result = patentsview.search("PFAS adsorption MXene", api_key="")
    assert "error" in result
    assert "API key" in result["error"]


def test_patentsview_requires_query(monkeypatch):
    monkeypatch.setenv("SOURCECLAW_PATENTSVIEW_API_KEY", "test-key")
    result = patentsview.search("   ")
    assert "error" in result


def test_patentsview_search_normalizes_fixture(monkeypatch):
    payload = json.loads((FIXTURES / "patentsview_search.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        assert req.headers.get("X-api-key") == "test-key"
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = patentsview.search("PFAS adsorption MXene", rows=10, cpc="B01J20", api_key="test-key")
    assert "error" not in result
    results = result["results"]
    assert len(results) == 2
    assert results[0]["type"] == "patent"
    assert results[0]["patent_id"] == "US10999001"
    assert results[0]["doi"] == ""
    assert results[0]["venue"] == "Acme Materials Inc"
    assert results[0]["authors"] == ["Silva, Joana"]
    assert results[0]["url"] == "https://patents.google.com/patent/US10999001"
    assert "First claim" in results[0]["abstract"]
    assert results[1]["patent_id"] == "US10999002"
    assert "First claim" not in results[1]["abstract"]


def test_patentsview_connector_network_failure_degrades_to_error(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fetcher._last_request_at.clear()

    result = patentsview.search("anything", api_key="test-key")
    assert "error" in result


def test_cli_patents_search_unknown_connector_errors_cleanly(monkeypatch):
    _isolated_db(monkeypatch, "patents_unknown_connector")
    summary = sourceclaw.cmd_patents_search("PFAS", ["not-a-connector"], rows=10, cpc=None, api_key="test-key")
    assert "error" in summary["connectors"]["not-a-connector"]
    assert summary["inserted"] == 0


def test_cli_patents_search_inserts_patents_and_advances_to_in_review(monkeypatch):
    _isolated_db(monkeypatch, "patents_pipeline")
    payload = json.loads((FIXTURES / "patentsview_search.json").read_text(encoding="utf-8"))

    def fake_urlopen(req, timeout=None):
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    summary = sourceclaw.cmd_patents_search(
        "PFAS adsorption MXene", ["patentsview"], rows=10, cpc="B01J20", api_key="test-key"
    )
    assert summary["connectors"]["patentsview"]["found"] == 2
    assert summary["inserted"] == 2
    assert summary["advanced"] == 2
    assert summary["dedup"]["processed"] == 2
    assert summary["score"]["processed"] == 2

    patents = registry.list_sources(source_type="patent")
    assert len(patents) == 2
    for p in patents:
        assert p["status"] == "in_review"
        assert p["patent_id"] in ("US10999001", "US10999002")
        assert p["trust_score"] is not None
        assert p["relevance_score"] > 0  # both fixtures mention PFAS/MXene/MOF keywords


def test_cli_patents_search_dedups_same_family_across_two_searches(monkeypatch):
    _isolated_db(monkeypatch, "patents_family_dedup")
    _fake_clock(monkeypatch)
    first_payload = json.loads((FIXTURES / "patentsview_search.json").read_text(encoding="utf-8"))
    repeat_payload = json.loads((FIXTURES / "patentsview_search_repeat.json").read_text(encoding="utf-8"))

    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        return FakeResponse(json.dumps(first_payload if calls["n"] == 1 else repeat_payload).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    sourceclaw.cmd_patents_search("PFAS adsorption MXene", ["patentsview"], rows=10, cpc=None, api_key="test-key")
    second = sourceclaw.cmd_patents_search("PFAS adsorption MXene", ["patentsview"], rows=10, cpc=None, api_key="test-key")

    assert second["inserted"] == 1  # the repeat fixture's title_norm differs, so it inserts as a new row...
    assert second["dedup"]["marked_duplicate"] == 1  # ...and the family-dedup cascade (WP-21) supersedes it

    us10999001_rows = [p for p in registry.list_sources(limit=100) if p.get("patent_id") == "US10999001"]
    assert len(us10999001_rows) == 2
    assert sum(1 for p in us10999001_rows if p["status"] == "superseded") == 1

    with db.connect() as conn:
        rows = conn.execute("SELECT method FROM duplicates").fetchall()
    assert ("patent_family",) in rows


# --- WP-20: RSS/Atom parsing, HTML extraction, feeds.yaml, feed pipeline ------------


def test_rss_naive_parser_parses_rss2_items(monkeypatch):
    monkeypatch.setitem(sys.modules, "feedparser", None)
    body = (FIXTURES / "rss_feed.xml").read_bytes()
    items = rss.parse(body)
    assert len(items) == 2
    assert items[0]["title"] == "EPA Announces New PFAS Drinking Water Standard"
    assert items[0]["url"] == "https://www.epa.gov/newsreleases/epa-announces-new-pfas-standard"
    assert items[0]["published_at"] is not None
    assert items[1]["guid"] == "https://www.epa.gov/newsreleases/epa-awards-grant-mxene-research"


def test_rss_naive_parser_parses_atom_entries(monkeypatch):
    monkeypatch.setitem(sys.modules, "feedparser", None)
    body = (FIXTURES / "atom_feed.xml").read_bytes()
    items = rss.parse(body)
    assert len(items) == 1
    assert items[0]["title"] == "ECHA Updates Candidate List with New PFAS Substances"
    assert items[0]["url"] == "https://echa.europa.eu/en/news/echa-updates-candidate-list-pfas"
    assert items[0]["published_at"] is not None


def test_rss_naive_parser_handles_garbage_xml_without_crashing(monkeypatch):
    monkeypatch.setitem(sys.modules, "feedparser", None)
    assert rss.parse(b"not xml at all") == []


def test_rss_naive_parser_handles_rss1_rdf_with_dc_date_and_accents(monkeypatch):
    """Regression test for a real bug caught during manual WP-20 validation
    against the live ANVISA feed (RSS 1.0/RDF, namespaced items, dates in
    <dc:date> not <pubDate>) - not synthetic, mirrors the real feed's shape."""
    monkeypatch.setitem(sys.modules, "feedparser", None)
    body = (FIXTURES / "rss1_rdf_feed.xml").read_bytes()
    items = rss.parse(body)
    assert len(items) == 2
    assert items[0]["title"] == "Anvisa determina apreensão de medicamento Lipoland"
    assert items[0]["url"] == "https://www.gov.br/example/noticias/anvisa-determina-apreensao"
    assert items[0]["published_at"] is not None
    assert "não possui registro" in items[0]["summary"]


def test_rss_parse_uses_stdlib_over_feedparser_for_well_formed_xml(monkeypatch):
    """feedparser is only a fallback for xml stdlib can't parse at all - proven
    necessary by a real bug (see the RDF regression test above): feedparser
    mis-decoded this exact feed shape live, stdlib didn't. A fake feedparser
    that would return a WRONG title, if ever consulted, proves stdlib wins
    first for anything well-formed."""
    class _WrongFeedparser:
        @staticmethod
        def parse(body):
            return type("P", (), {"entries": [{"title": "SHOULD NOT BE USED", "link": "x", "summary": "", "id": "x"}]})()

    monkeypatch.setitem(sys.modules, "feedparser", _WrongFeedparser)
    body = (FIXTURES / "rss1_rdf_feed.xml").read_bytes()
    items = rss.parse(body)
    assert items[0]["title"] == "Anvisa determina apreensão de medicamento Lipoland"


def test_rss_parse_prefers_feedparser_when_available(monkeypatch):
    class _FakeParsed:
        entries = [
            {
                "title": "Fake feedparser item",
                "link": "https://www.epa.gov/x",
                "summary": "<p>hi there</p>",
                "published": "Mon, 01 Jan 2024 00:00:00 GMT",
                "id": "guid-1",
            }
        ]

    class _FakeFeedparser:
        @staticmethod
        def parse(body):
            return _FakeParsed()

    monkeypatch.setitem(sys.modules, "feedparser", _FakeFeedparser)
    items = rss.parse(b"<rss></rss>")
    assert len(items) == 1
    assert items[0]["title"] == "Fake feedparser item"
    assert items[0]["summary"] == "hi there"  # <p> tags stripped
    assert items[0]["guid"] == "guid-1"


def test_rss_fetch_and_parse_reuses_fetcher_and_degrades_on_network_failure(monkeypatch):
    _isolated_db(monkeypatch, "rss_fetch_fail")

    def fake_urlopen(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = rss.fetch_and_parse("https://www.epa.gov/newsreleases/rss")
    assert "error" in result


def test_extract_html_strips_nav_header_footer_keeps_article():
    html = (FIXTURES / "news_page.html").read_text(encoding="utf-8")
    result = html_extract.extract_text(html)
    assert "OECD Chemical Safety" in result["text"]
    assert "adsorption capacity testing protocols" in result["text"]
    assert "Home | About | Contact" not in result["text"]
    assert "Copyright 2024" not in result["text"]
    assert result["title"] == "OECD - Chemical Safety and Biosafety Update"


def test_extract_html_falls_back_to_naive_when_lxml_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "lxml", None)
    monkeypatch.setitem(sys.modules, "lxml.html", None)
    html = (FIXTURES / "news_page.html").read_text(encoding="utf-8")
    result = html_extract.extract_text(html)
    assert result["extractor"] == "naive"
    assert "OECD Chemical Safety" in result["text"]


def test_generic_http_fetch_page_normalizes_fixture(monkeypatch):
    _isolated_db(monkeypatch, "generic_http_fetch")
    html_bytes = (FIXTURES / "news_page.html").read_bytes()

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        return FakeResponse(html_bytes, headers=FakeHeaders({"content-type": "text/html"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generic_http.fetch_page("https://www.oecd.org/en/topics/chemical-safety.html")
    assert "error" not in result
    assert result["content_sha256"] == hashlib.sha256(html_bytes).hexdigest()
    assert "OECD Chemical Safety" in result["text"]
    assert result["title"] == "OECD - Chemical Safety and Biosafety Update"


def test_generic_http_blocked_by_robots_degrades_cleanly(monkeypatch):
    _isolated_db(monkeypatch, "generic_http_robots")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nDisallow: /\n")
        raise AssertionError("should not fetch content when robots disallows")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generic_http.fetch_page("https://blocked.example.com/page")
    assert "error" in result
    assert result["blocked_reason"] == "robots"


def test_generic_http_decodes_legacy_charset_from_content_type_header(monkeypatch):
    """Regression coverage for a real bug found during WP-20 manual validation:
    government/legacy pages often serve non-UTF-8 bytes; blindly decoding as
    UTF-8 silently mangled accented text into mojibake instead of erroring."""
    _isolated_db(monkeypatch, "generic_http_charset_header")
    html = "<html><head><title>Notícia</title></head><body><article>" + ("x" * 200) + "ção</article></body></html>"
    body = html.encode("iso-8859-1")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        return FakeResponse(body, headers=FakeHeaders({"content-type": "text/html; charset=iso-8859-1"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generic_http.fetch_page("https://legacy.example.gov/page")
    assert "error" not in result
    assert result["title"] == "Notícia"
    assert "ção" in result["text"]


def test_generic_http_decodes_legacy_charset_from_meta_tag(monkeypatch):
    _isolated_db(monkeypatch, "generic_http_charset_meta")
    html = (
        '<html><head><meta charset="iso-8859-1"><title>Notícia</title></head>'
        "<body><article>" + ("x" * 200) + "ção</article></body></html>"
    )
    body = html.encode("iso-8859-1")

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        # no charset in the HTTP header this time - only the <meta> tag has it
        return FakeResponse(body, headers=FakeHeaders({"content-type": "text/html"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = generic_http.fetch_page("https://legacy2.example.gov/page")
    assert "error" not in result
    assert result["title"] == "Notícia"
    assert "ção" in result["text"]


def test_feeds_yaml_parser_handles_allowlist_and_feed_fields():
    text = """
# comment line
allowlist:
  - epa.gov
  - echa.europa.eu

feeds:
  - name: "EPA PFAS Newsroom"
    kind: rss
    url: https://www.epa.gov/newsreleases/rss  # inline comment
    enabled: true
  - name: OECD Page
    kind: page
    url: https://www.oecd.org/page.html
    enabled: false
"""
    parsed = feeds._parse_feeds_yaml(text)
    assert parsed["allowlist"] == ["epa.gov", "echa.europa.eu"]
    assert len(parsed["feeds"]) == 2
    assert parsed["feeds"][0] == {
        "name": "EPA PFAS Newsroom",
        "kind": "rss",
        "url": "https://www.epa.gov/newsreleases/rss",
        "enabled": True,
    }
    assert parsed["feeds"][1]["kind"] == "page"
    assert parsed["feeds"][1]["enabled"] is False


def test_load_feeds_config_missing_file_returns_empty(monkeypatch):
    _isolated_db(monkeypatch, "feeds_missing")
    config = feeds.load_feeds_config()
    assert config == {"allowlist": [], "feeds": []}


def test_load_feeds_config_rejects_missing_url(monkeypatch):
    _isolated_db(monkeypatch, "feeds_bad_url")
    _write_feeds_yaml("feeds:\n  - name: No URL Feed\n    kind: rss\n")
    config = feeds.load_feeds_config()
    assert "error" in config


def test_load_feeds_config_rejects_unknown_kind(monkeypatch):
    _isolated_db(monkeypatch, "feeds_bad_kind")
    _write_feeds_yaml("feeds:\n  - name: Bad Kind Feed\n    kind: video\n    url: https://example.com/feed\n")
    config = feeds.load_feeds_config()
    assert "error" in config


def test_host_allowed_matches_exact_and_subdomain_not_lookalike():
    assert feeds._host_allowed("news.epa.gov", ["epa.gov"]) is True
    assert feeds._host_allowed("epa.gov", ["epa.gov"]) is True
    assert feeds._host_allowed("epa.gov.evil.com", ["epa.gov"]) is False
    assert feeds._host_allowed("other.example.com", ["epa.gov"]) is False


def _epa_rss_urlopen(rss_xml: bytes, per_item_html: bytes):
    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        if "rss" in url:
            return FakeResponse(rss_xml, headers=FakeHeaders({"content-type": "application/rss+xml"}))
        # give each distinct article URL distinct content so content-hash dedup
        # doesn't collapse two genuinely different items into one.
        tagged = per_item_html.replace(b"<title>", f"<title>{url} - ".encode())
        return FakeResponse(tagged, headers=FakeHeaders({"content-type": "text/html"}))

    return fake_urlopen


def test_cli_feeds_run_rss_inserts_news_and_advances_to_in_review(monkeypatch):
    _isolated_db(monkeypatch, "feeds_rss_pipeline")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: EPA Test Feed\n    kind: rss\n    url: https://www.epa.gov/newsreleases/rss\n    enabled: true\n"
    )
    rss_xml = (FIXTURES / "rss_feed.xml").read_bytes()
    news_html = (FIXTURES / "news_page.html").read_bytes()
    monkeypatch.setattr("urllib.request.urlopen", _epa_rss_urlopen(rss_xml, news_html))

    summary = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert summary["inserted"] == 2
    assert summary["blocked_off_allowlist"] == 0
    assert summary["dedup"]["processed"] == 2
    assert summary["score"]["processed"] == 2

    news_sources = registry.list_sources(source_type="news")
    assert len(news_sources) == 2
    for s in news_sources:
        assert s["status"] == "in_review"
        assert s["trust_score"] is not None
        assert s["trust_score"] < 0.5  # WP-20 step 5: news defaults to a lower trust_score

    second = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert second["inserted"] == 0
    assert second["skipped_existing"] == 2


def test_cli_feeds_run_blocks_items_outside_allowlist(monkeypatch):
    _isolated_db(monkeypatch, "feeds_blocked")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: Mixed Domain Feed\n    kind: rss\n    url: https://www.epa.gov/newsreleases/rss\n    enabled: true\n"
    )
    mixed_rss = (
        b'<?xml version="1.0"?><rss version="2.0"><channel>'
        b"<item><title>Allowed item</title><link>https://www.epa.gov/newsreleases/allowed</link>"
        b"<description>ok</description><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>"
        b"<guid>https://www.epa.gov/newsreleases/allowed</guid></item>"
        b"<item><title>Off-allowlist item</title><link>https://random-blog.example.com/post</link>"
        b"<description>nope</description><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>"
        b"<guid>https://random-blog.example.com/post</guid></item>"
        b"</channel></rss>"
    )
    news_html = (FIXTURES / "news_page.html").read_bytes()
    monkeypatch.setattr("urllib.request.urlopen", _epa_rss_urlopen(mixed_rss, news_html))

    summary = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert summary["inserted"] == 1
    assert summary["blocked_off_allowlist"] == 1
    urls = {s["url"] for s in registry.list_sources(source_type="news")}
    assert urls == {"https://www.epa.gov/newsreleases/allowed"}


def test_cli_feeds_run_page_dedups_by_content_hash_across_runs(monkeypatch):
    _isolated_db(monkeypatch, "feeds_page_pipeline")
    _write_feeds_yaml(
        "allowlist:\n  - oecd.org\n"
        "feeds:\n  - name: OECD Chem Safety Page\n    kind: page\n"
        "    url: https://www.oecd.org/en/topics/chemical-safety.html\n    enabled: true\n"
    )
    news_html = (FIXTURES / "news_page.html").read_bytes()

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("/robots.txt"):
            return FakeResponse(b"User-agent: *\nAllow: /\n")
        return FakeResponse(news_html, headers=FakeHeaders({"content-type": "text/html"}))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    first = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert first["inserted"] == 1
    docs = registry.list_sources(source_type="official_doc")
    assert len(docs) == 1
    assert docs[0]["status"] == "in_review"
    assert docs[0]["trust_score"] > 0.5  # official_doc's base trust (0.75) beats news (0.3)

    second = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert second["inserted"] == 0
    assert second["skipped_existing"] == 1
    assert len(registry.list_sources(source_type="official_doc")) == 1


def test_cli_feeds_run_unreachable_feed_records_error_without_crash(monkeypatch):
    _isolated_db(monkeypatch, "feeds_unreachable")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: Offline Feed\n    kind: rss\n    url: https://www.epa.gov/x/rss\n    enabled: true\n"
    )

    def fake_urlopen(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    summary = sourceclaw.cmd_feeds_run(limit=20, feed_filter=None)
    assert summary["inserted"] == 0
    assert summary["feeds"]["Offline Feed"]["error"]


def test_feeds_list_flags_silent_feed(monkeypatch):
    _isolated_db(monkeypatch, "feeds_silence")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: Stale Feed\n    kind: rss\n    url: https://www.epa.gov/x/rss\n    enabled: true\n"
    )
    old_timestamp = time.time() - 30 * 86400
    registry.record_feed_run("Stale Feed", new_items=0, last_item_at=old_timestamp)

    status = feeds.list_feed_status()
    assert status["feeds"][0]["silent"] is True

    registry.record_feed_run("Stale Feed", new_items=1, last_item_at=time.time())
    status2 = feeds.list_feed_status()
    assert status2["feeds"][0]["silent"] is False


def test_cmd_status_includes_feed_silence_info(monkeypatch):
    _isolated_db(monkeypatch, "status_feeds")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: Quiet Feed\n    kind: rss\n    url: https://www.epa.gov/x/rss\n    enabled: true\n"
    )
    status = sourceclaw.cmd_status()
    assert status["feeds"][0]["name"] == "Quiet Feed"
    assert status["feeds"][0]["silent"] is True  # never run yet


def test_cmd_status_without_feeds_yaml_returns_empty_feeds_list(monkeypatch):
    _isolated_db(monkeypatch, "status_no_feeds")
    status = sourceclaw.cmd_status()
    assert status["feeds"] == []


def test_cli_feeds_list_and_run_argv(monkeypatch, capsys):
    _isolated_db(monkeypatch, "cli_feeds_argv")
    _write_feeds_yaml(
        "allowlist:\n  - epa.gov\n"
        "feeds:\n  - name: CLI Feed\n    kind: rss\n    url: https://www.epa.gov/x/rss\n    enabled: true\n"
    )

    sys.argv = ["sourceclaw", "feeds", "list"]
    with pytest.raises(SystemExit) as exc:
        sourceclaw.main()
    assert exc.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["feeds"][0]["name"] == "CLI Feed"

    def fake_urlopen(req, timeout=None):
        raise OSError("offline")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    sys.argv = ["sourceclaw", "feeds", "run", "--limit", "5"]
    with pytest.raises(SystemExit) as exc2:
        sourceclaw.main()
    assert exc2.value.code == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["feeds"]["CLI Feed"]["error"]
