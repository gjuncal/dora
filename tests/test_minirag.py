import hashlib
import pathlib
import sqlite3
import sys
import time
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import minirag  # type: ignore  # noqa: E402


def _configure_isolated_rag(monkeypatch, name: str) -> pathlib.Path:
    base = ROOT / "tmp" / f"{name}_{uuid.uuid4().hex}"
    rag_dir = base / "rag"
    monkeypatch.setattr(minirag, "RAG_DIR", rag_dir)
    monkeypatch.setattr(minirag, "INDEX_DIR", rag_dir / "indexes")
    monkeypatch.setattr(minirag, "ACTIVE_STACK_FILE", rag_dir / "active_stack.json")
    monkeypatch.setattr(minirag, "SPIKE_REPORT_FILE", rag_dir / "spike_report.json")
    monkeypatch.setattr(minirag, "META_DB", rag_dir / "metadata.db")
    monkeypatch.setattr(minirag, "CORPORA_DIR", base / "rag_corpora")
    return base


def _configure_memory_metadata(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE docs (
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
    conn.execute("CREATE INDEX idx_docs_sha_combo ON docs(sha256, combo)")
    conn.execute(
        """
        CREATE TABLE chunks (
          chunk_id TEXT PRIMARY KEY,
          doc_id TEXT NOT NULL,
          combo TEXT NOT NULL,
          chunk_index INTEGER NOT NULL,
          source TEXT NOT NULL,
          page INTEGER,
          text TEXT NOT NULL,
          vector TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX idx_chunks_combo ON chunks(combo)")
    conn.commit()
    monkeypatch.setattr(minirag, "_meta_connect", lambda: conn)


def test_minirag_hash_baseline_retrieves_expected_documents(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_baseline")
    _configure_memory_metadata(monkeypatch)
    docs = base / "docs"
    docs.mkdir(parents=True)

    (docs / "polymer_crosslinking.md").write_text(
        "\n\n".join(
            [
                "Epoxy polymer crosslinking uses amine curing agents to create dense thermoset networks. "
                "Gel fraction, conversion, and glass transition temperature are core measurements.",
                "Molecular simulation of crosslinked epoxy often tracks chain mobility and residual reactive groups.",
            ]
        ),
        encoding="utf-8",
    )
    (docs / "slurm_dispatch.md").write_text(
        "\n\n".join(
            [
                "SLURM job dispatch uses sbatch scripts, partitions, nodes, walltime, and module loading. "
                "A scheduler queue reports pending and running jobs.",
                "DPDispatcher can submit computational chemistry workloads to remote HPC clusters.",
            ]
        ),
        encoding="utf-8",
    )
    (docs / "garden_noise.md").write_text(
        "\n\n".join(
            [
                "Tomato seedlings require regular watering, sunlight, compost, and gentle pruning. "
                "Garden soil moisture changes after rain.",
                "This document is unrelated noise for retrieval evaluation.",
            ]
        ),
        encoding="utf-8",
    )

    combo = "hash256_jsonl_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)

    assert summary["ingested"] == 3
    assert summary["failed"] == 0

    polymer_results = minirag.query("amine epoxy crosslinking gel fraction", top_k=2, combo=combo)
    hpc_results = minirag.query("slurm sbatch walltime scheduler queue", top_k=2, combo=combo)

    assert any(result["source"] == "polymer_crosslinking.md" for result in polymer_results)
    assert any(result["source"] == "slurm_dispatch.md" for result in hpc_results)
    assert polymer_results[0]["source"] != "garden_noise.md"
    assert hpc_results[0]["source"] != "garden_noise.md"


def test_ingest_real_two_column_pdf_via_wp12_docops_extractor(monkeypatch):
    """WP-12: _extract_pages's PDF branch now delegates to picoclaw_core.docops's
    pdfplumber-based extractor - previously untested here (no pypdf/pdfplumber
    installed when this test file was first written). Uses the same real,
    2-column, generated academic-style PDF fixture as tests/test_docops.py."""
    base = _configure_isolated_rag(monkeypatch, "minirag_pdf_ingest")
    _configure_memory_metadata(monkeypatch)
    docs = base / "docs"
    docs.mkdir(parents=True)

    fixture = ROOT / "tests" / "fixtures" / "docops" / "two_column_science.pdf"
    (docs / "two_column_science.pdf").write_bytes(fixture.read_bytes())

    combo = "hash256_jsonl_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 1
    assert summary["failed"] == 0

    results = minirag.query("MXene PFOA adsorption DFT", top_k=1, combo=combo)
    assert results
    assert results[0]["source"] == "two_column_science.pdf"
    assert results[0].get("covered", True) is not False


def test_embed_hash_matches_existing_hash_embedding():
    assert minirag.embed("epoxy amine network", provider="hash", dim=16) == minirag._embed_hash("epoxy amine network", 16)


def test_optional_embedding_provider_returns_friendly_error(monkeypatch):
    real_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "sentence_transformers":
            raise ImportError("missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)

    with pytest.raises(RuntimeError, match="local_sentence_transformers unavailable"):
        minirag.embed("anything", provider="local_sentence_transformers", dim=128)


def test_lexical_reranker_promotes_specific_term_match(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_rerank")
    _configure_memory_metadata(monkeypatch)
    docs = base / "docs"
    docs.mkdir(parents=True)

    (docs / "alpha_general.md").write_text(
        "Catalyst performance depends on temperature pressure solvent reactor kinetics. "
        "This broad note repeats catalyst reactor kinetics for general retrieval.",
        encoding="utf-8",
    )
    (docs / "beta_specific.md").write_text(
        "Zirconocene catalyst selectivity mentions metallocene ligand insertion and stereoregular polymerization. "
        "The unique term zirconocene should identify this specific document.",
        encoding="utf-8",
    )

    combo = "hash256_jsonl_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 2

    results = minirag.query("zirconocene catalyst selectivity", top_k=1, combo=combo, rerank="lexical")

    assert results[0]["source"] == "beta_specific.md"


def test_query_results_carry_citation_fields(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_citation")
    docs = base / "docs"
    docs.mkdir(parents=True)

    content = (
        "Perovskite oxide oxygen vacancy formation energy depends strongly on the B-site cation choice. "
        "Defect chemistry models track vacancy concentration as a function of oxygen partial pressure."
    )
    doc_path = docs / "citation_source.md"
    doc_path.write_text(content, encoding="utf-8")
    expected_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()

    combo = "hash256_jsonl_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 1

    results = minirag.query("perovskite oxygen vacancy formation energy", top_k=1, combo=combo)

    assert results[0]["covered"] is True
    assert results[0]["title"] == "citation_source.md"
    assert results[0]["sha256"] == expected_sha
    assert results[0]["page"] is None  # single-blob source (txt/md), not a multi-page PDF
    assert isinstance(results[0]["offset"], int) and results[0]["offset"] >= 0
    assert results[0]["ingested_at"] == time.strftime("%Y-%m-%d")


def test_query_below_relevance_threshold_declares_not_covered(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_not_covered")
    docs = base / "docs"
    docs.mkdir(parents=True)
    (docs / "unrelated.md").write_text(
        "Tomato seedlings require regular watering, sunlight, compost, and gentle pruning in garden soil.",
        encoding="utf-8",
    )

    combo = "hash256_jsonl_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 1

    results = minirag.query("zzzxxxyyy qqqwwweee unmatched jargon", top_k=3, combo=combo)

    assert len(results) == 1
    assert results[0]["covered"] is False
    assert results[0]["chunk"] is None
    assert "nao cobre" in results[0]["message"]


def test_chunk_pages_with_offsets_assigns_page_only_for_multipage_sources():
    single_page = minirag._chunk_pages_with_offsets(
        [
            "Paragraph one is long enough to survive the minimum chunk size filter for retrieval.\n\n"
            "Paragraph two also has enough length to survive the minimum chunk size filter as well."
        ],
        "paragraph",
    )
    assert single_page
    assert all(page is None for _text, page, _offset in single_page)
    assert all(isinstance(offset, int) and offset >= 0 for _text, _page, offset in single_page)

    multi_page = minirag._chunk_pages_with_offsets(
        [
            "Page one paragraph content that is long enough to survive the minimum chunk size filter.",
            "Page two paragraph content that is also long enough to survive the minimum chunk size filter.",
        ],
        "paragraph",
    )
    pages_seen = [page for _text, page, _offset in multi_page]
    assert pages_seen[0] == 1
    assert pages_seen[-1] == 2


def test_embed_with_fallback_degrades_to_hash_when_provider_fails(monkeypatch):
    def fake_embed(text, provider, dim):
        raise RuntimeError("Embedding provider ollama_embeddings unavailable: connection refused")

    monkeypatch.setattr(minirag, "embed", fake_embed)

    result = minirag.embed_with_fallback("epoxy amine network", "ollama_embeddings", 16)

    assert result == minirag._embed_hash("epoxy amine network", 16)


def test_ollama_combo_ingest_and_query_with_mocked_embedding(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_ollama_combo")
    docs = base / "docs"
    docs.mkdir(parents=True)
    (docs / "mxene.md").write_text(
        "Ti3C2Tx MXene surface terminations O OH F strongly affect PFOA adsorption energy on the basal plane.",
        encoding="utf-8",
    )

    calls = []

    def fake_embed(text, provider, dim):
        calls.append(provider)
        assert provider == "ollama_embeddings"
        return minirag._embed_hash(text, dim)

    monkeypatch.setattr(minirag, "embed", fake_embed)

    combo = "ollama_sqlite_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 1
    assert calls

    results = minirag.query("PFOA adsorption MXene surface termination", top_k=1, combo=combo)
    assert results[0]["covered"] is True
    assert results[0]["source"] == "mxene.md"


def test_ollama_combo_ingest_falls_back_to_hash_when_ollama_down(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_ollama_down")
    docs = base / "docs"
    docs.mkdir(parents=True)
    (docs / "offline.md").write_text(
        "UiO-66-NH2 defect engineering changes PFOS binding affinity through amine functionalization sites.",
        encoding="utf-8",
    )

    def fake_embed(text, provider, dim):
        raise RuntimeError("Embedding provider ollama_embeddings unavailable: connection refused")

    monkeypatch.setattr(minirag, "embed", fake_embed)

    combo = "ollama_sqlite_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 1  # falls back to hash instead of failing the whole ingest

    results = minirag.query("UiO-66-NH2 PFOS binding amine functionalization", top_k=1, combo=combo)
    assert results[0]["covered"] is True


def test_corpus_snapshot_manifest_reproducible_after_reingest(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_snapshot")
    docs = base / "docs"
    docs.mkdir(parents=True)

    (docs / "doc_a.md").write_text(
        "Perovskite oxide oxygen vacancy formation energy depends on the B-site cation choice. "
        "Defect chemistry models track vacancy concentration versus oxygen partial pressure.",
        encoding="utf-8",
    )
    (docs / "doc_b.md").write_text(
        "Zeolite framework aluminum siting controls Bronsted acid site density and catalytic activity. "
        "Al distribution is probed by NMR and correlated with cracking selectivity.",
        encoding="utf-8",
    )

    combo = "hash512_sqlite_paragraph"
    summary = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary["ingested"] == 2

    manifest_1 = minirag.corpus_snapshot("mestrado_v1", combo=combo)
    assert "error" not in manifest_1
    assert manifest_1["doc_count"] == 2
    assert manifest_1["combo"] == combo
    assert (minirag.CORPORA_DIR / "mestrado_v1" / "manifest.json").exists()
    docs_1 = sorted((d["doc_id"], d["sha256"]) for d in manifest_1["docs"])

    results_before = minirag.query("perovskite oxygen vacancy formation energy", top_k=2, combo=combo)
    assert results_before[0]["covered"] is True

    minirag._clear_combo_store(combo)
    summary_2 = minirag.ingest_batch(docs, combo=combo, recursive=False)
    assert summary_2["ingested"] == 2  # store was cleared, so this re-ingests rather than dedup-skipping

    manifest_2 = minirag.corpus_snapshot("mestrado_v2", combo=combo)
    docs_2 = sorted((d["doc_id"], d["sha256"]) for d in manifest_2["docs"])
    assert docs_1 == docs_2  # same files -> identical doc_id/sha256 after re-ingest

    results_after = minirag.query("perovskite oxygen vacancy formation energy", top_k=2, combo=combo)
    assert [r["chunk"] for r in results_before] == [r["chunk"] for r in results_after]
    assert [r["score"] for r in results_before] == [r["score"] for r in results_after]


def test_query_with_snapshot_validates_combo_match(monkeypatch):
    base = _configure_isolated_rag(monkeypatch, "minirag_snapshot_validate")
    docs = base / "docs"
    docs.mkdir(parents=True)
    (docs / "solo.md").write_text(
        "Graphene oxide reduction pathways influence sheet conductivity and defect density substantially.",
        encoding="utf-8",
    )

    combo = "hash256_jsonl_paragraph"
    minirag.ingest_batch(docs, combo=combo, recursive=False)
    minirag.corpus_snapshot("graphene_v1", combo=combo)

    ok = minirag.query("graphene oxide reduction conductivity", top_k=1, combo=combo, snapshot="graphene_v1")
    assert ok[0]["snapshot"] == "graphene_v1"
    assert ok[0]["covered"] is True

    mismatched = minirag.query(
        "graphene oxide reduction conductivity", top_k=1, combo="hash512_sqlite_paragraph", snapshot="graphene_v1"
    )
    assert mismatched[0]["covered"] is False
    assert "taken against" in mismatched[0]["chunk"]

    missing = minirag.query("graphene oxide reduction conductivity", top_k=1, combo=combo, snapshot="does_not_exist")
    assert missing[0]["covered"] is False
