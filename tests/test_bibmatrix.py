import json
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bibmatrix  # type: ignore  # noqa: E402


def _isolated_db(monkeypatch, name: str) -> pathlib.Path:
    base = ROOT / "tmp" / f"{name}_{uuid.uuid4().hex}"
    monkeypatch.setattr(bibmatrix, "SOURCES_DIR", base)
    monkeypatch.setattr(bibmatrix, "MATRIX_DB", base / "matrix.db")
    return base


def test_add_entry_generates_citekey_and_defaults(monkeypatch):
    _isolated_db(monkeypatch, "add_basic")
    entry = bibmatrix.add_entry(
        {"title": "PFOA adsorption on MXene", "authors": "Silva, J.", "year": 2024, "type": "article"}
    )
    assert entry["citekey"] == "Silva2024"
    assert entry["status_leitura"] == "a_ler"
    assert entry["id"]
    assert entry["created_at"] == entry["updated_at"]


def test_citekey_collision_gets_suffix(monkeypatch):
    _isolated_db(monkeypatch, "citekey_collision")
    e1 = bibmatrix.add_entry({"authors": "Silva, J.", "year": 2024})
    e2 = bibmatrix.add_entry({"authors": "Silva, J.", "year": 2024})
    e3 = bibmatrix.add_entry({"authors": "Silva, J.", "year": 2024})
    assert e1["citekey"] == "Silva2024"
    assert e2["citekey"] == "Silva2024a"
    assert e3["citekey"] == "Silva2024b"


def test_citekey_strips_accents_for_ascii_safety(monkeypatch):
    _isolated_db(monkeypatch, "citekey_ascii")
    entry = bibmatrix.add_entry({"authors": "Conceicao, A.", "year": 2023})
    assert entry["citekey"].isascii()
    entry2 = bibmatrix.add_entry({"authors": "Müller, H.", "year": 2022})
    assert entry2["citekey"] == "Muller2022"


def test_get_and_update_entry(monkeypatch):
    _isolated_db(monkeypatch, "update")
    entry = bibmatrix.add_entry({"authors": "Costa, R.", "year": 2021, "material": "MXene"})
    fetched = bibmatrix.get_entry(entry["id"])
    assert fetched["material"] == "MXene"

    updated = bibmatrix.update_entry(entry["id"], {"material": "MOF", "pfas": "PFOA"})
    assert updated["material"] == "MOF"
    assert updated["pfas"] == "PFOA"
    assert updated["updated_at"] >= entry["updated_at"]


def test_update_unknown_id_returns_error(monkeypatch):
    _isolated_db(monkeypatch, "update_missing")
    result = bibmatrix.update_entry("does-not-exist", {"material": "MOF"})
    assert "error" in result


def test_delete_entry(monkeypatch):
    _isolated_db(monkeypatch, "delete")
    entry = bibmatrix.add_entry({"authors": "Lima, P.", "year": 2020})
    result = bibmatrix.delete_entry(entry["id"])
    assert result["deleted"] == entry["id"]
    assert "error" in bibmatrix.get_entry(entry["id"])


def test_list_filters_by_material_pfas_metodo_status(monkeypatch):
    _isolated_db(monkeypatch, "list_filters")
    bibmatrix.add_entry({"authors": "A, A.", "year": 2020, "material": "MXene", "pfas": "PFOA", "metodo": "batch"})
    bibmatrix.add_entry({"authors": "B, B.", "year": 2021, "material": "MOF", "pfas": "PFOS", "metodo": "column"})
    bibmatrix.add_entry({"authors": "C, C.", "year": 2022, "material": "MXene", "pfas": "PFOS", "metodo": "batch"})

    assert len(bibmatrix.list_entries(material="MXene")) == 2
    assert len(bibmatrix.list_entries(pfas="PFOS")) == 2
    assert len(bibmatrix.list_entries(metodo="batch")) == 2
    assert len(bibmatrix.list_entries(material="MXene", pfas="PFOA")) == 1

    third = bibmatrix.list_entries(material="MXene", pfas="PFOS")[0]
    bibmatrix.mark_read(third["id"])  # will fail without required fields, still status unchanged
    assert len(bibmatrix.list_entries(status="a_ler")) == 3


def test_list_search_matches_title_and_authors(monkeypatch):
    _isolated_db(monkeypatch, "list_search")
    bibmatrix.add_entry({"authors": "Doe, J.", "year": 2020, "title": "Nanofiber adsorbents for PFAS"})
    bibmatrix.add_entry({"authors": "Roe, R.", "year": 2020, "title": "Unrelated topic"})
    results = bibmatrix.list_entries(search="PFAS")
    assert len(results) == 1
    results_author = bibmatrix.list_entries(search="Roe")
    assert len(results_author) == 1


def test_mark_read_requires_minimum_fields(monkeypatch):
    _isolated_db(monkeypatch, "mark_read_missing")
    entry = bibmatrix.add_entry({"authors": "Nunes, F.", "year": 2019})
    result = bibmatrix.mark_read(entry["id"])
    assert "error" in result
    assert set(result["missing"]) == set(bibmatrix.MARK_READ_REQUIRED_FIELDS)
    assert bibmatrix.get_entry(entry["id"])["status_leitura"] == "a_ler"


def test_mark_read_succeeds_when_fields_present(monkeypatch):
    _isolated_db(monkeypatch, "mark_read_ok")
    entry = bibmatrix.add_entry(
        {
            "authors": "Nunes, F.",
            "year": 2019,
            "metodo": "batch isotherm",
            "material": "MXene",
            "pfas": "PFOA",
            "limitacoes": "small dataset",
            "decisao_uso": "cite in background",
        }
    )
    result = bibmatrix.mark_read(entry["id"])
    assert result["status_leitura"] == "lido"


def test_validate_doi():
    assert bibmatrix.validate_doi("10.1021/acs.est.0c01234") is True
    assert bibmatrix.validate_doi("not-a-doi") is False
    assert bibmatrix.validate_doi("") is False
    assert bibmatrix.validate_doi("10.1234/has space") is False


def test_crossref_lookup_rejects_invalid_doi_offline():
    result = bibmatrix.crossref_lookup("not-a-doi")
    assert "error" in result


def test_crossref_lookup_mocked_success(monkeypatch):
    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    payload = {
        "message": {
            "DOI": "10.1021/acs.est.0c01234",
            "title": ["PFOA removal by MXene"],
            "author": [{"family": "Silva", "given": "J."}, {"family": "Costa", "given": "R."}],
            "container-title": ["Environmental Science & Technology"],
            "published-print": {"date-parts": [[2023]]},
            "type": "journal-article",
        }
    }

    def fake_urlopen(req, timeout=15):
        return FakeResponse(payload)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    result = bibmatrix.crossref_lookup("10.1021/acs.est.0c01234")
    assert result["title"] == "PFOA removal by MXene"
    assert result["authors"] == "Silva, J.; Costa, R."
    assert result["year"] == 2023
    assert result["venue"] == "Environmental Science & Technology"
    assert result["type"] == "article"


def test_crossref_lookup_network_failure_degrades_to_error(monkeypatch):
    def fake_urlopen(req, timeout=15):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = bibmatrix.crossref_lookup("10.1021/acs.est.0c01234")
    assert "error" in result


def test_add_entry_with_auto_fills_from_crossref(monkeypatch):
    _isolated_db(monkeypatch, "add_auto")

    def fake_lookup(doi):
        return {
            "doi": doi,
            "title": "Auto-filled title",
            "authors": "Alves, M.",
            "year": 2022,
            "venue": "Some Journal",
            "type": "article",
        }

    monkeypatch.setattr(bibmatrix, "crossref_lookup", fake_lookup)
    entry = bibmatrix.add_entry({"doi": "10.1021/acs.est.0c01234"}, auto=True)
    assert entry["title"] == "Auto-filled title"
    assert entry["citekey"] == "Alves2022"


def test_add_entry_with_auto_does_not_overwrite_explicit_fields(monkeypatch):
    _isolated_db(monkeypatch, "add_auto_explicit")

    def fake_lookup(doi):
        return {"doi": doi, "title": "Crossref title", "authors": "Alves, M.", "year": 2022}

    monkeypatch.setattr(bibmatrix, "crossref_lookup", fake_lookup)
    entry = bibmatrix.add_entry(
        {"doi": "10.1021/acs.est.0c01234", "title": "My own title"}, auto=True
    )
    assert entry["title"] == "My own title"


def test_export_bib_produces_balanced_braces_and_required_fields(monkeypatch):
    base = _isolated_db(monkeypatch, "export_bib")
    bibmatrix.add_entry(
        {
            "authors": "Silva, J.",
            "year": 2024,
            "title": "PFOA & PFOS removal (a study)",
            "venue": "J. Env. Sci.",
            "type": "article",
            "doi": "10.1021/acs.est.0c01234",
        }
    )
    out = base / "export.bib"
    result = bibmatrix.export_entries("bib", out)
    assert result["written"] is True
    assert result["count"] == 1

    content = out.read_text(encoding="utf-8")
    assert content.count("{") == content.count("}")
    assert content.startswith("@article{Silva2024,")
    assert "author = {Silva, J.}" in content
    assert "title = " in content
    assert "year = {2024}" in content
    assert "doi = {10.1021/acs.est.0c01234}" in content
    # special bibtex characters must be escaped, not left raw
    assert "PFOA \\& PFOS" in content


def test_export_bib_without_venue_falls_back_to_misc(monkeypatch):
    base = _isolated_db(monkeypatch, "export_bib_misc")
    bibmatrix.add_entry({"authors": "Rocha, T.", "year": 2020, "title": "Preprint work", "type": "preprint"})
    out = base / "export.bib"
    bibmatrix.export_entries("bib", out)
    content = out.read_text(encoding="utf-8")
    assert content.startswith("@misc{Rocha2020,")


def test_export_csv_has_header_and_rows(monkeypatch):
    base = _isolated_db(monkeypatch, "export_csv")
    bibmatrix.add_entry({"authors": "Reis, C.", "year": 2018, "material": "MOF", "pfas": "PFOS"})
    bibmatrix.add_entry({"authors": "Alves, D.", "year": 2019, "material": "MXene", "pfas": "PFOA"})
    out = base / "export.csv"
    result = bibmatrix.export_entries("csv", out)
    assert result["count"] == 2

    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",")[0:2] == ["id", "citekey"]
    assert len(lines) == 3  # header + 2 rows


def test_export_respects_filters_and_ids(monkeypatch):
    base = _isolated_db(monkeypatch, "export_filters")
    a = bibmatrix.add_entry({"authors": "Reis, C.", "year": 2018, "material": "MOF"})
    b = bibmatrix.add_entry({"authors": "Alves, D.", "year": 2019, "material": "MXene"})
    bibmatrix.add_entry({"authors": "Nunes, E.", "year": 2020, "material": "MXene"})

    out = base / "filtered.csv"
    result = bibmatrix.export_entries("csv", out, material="MXene")
    assert result["count"] == 2

    out2 = base / "by_ids.csv"
    result2 = bibmatrix.export_entries("csv", out2, ids=[a["id"], b["id"]])
    assert result2["count"] == 2


def test_export_unknown_format_returns_error(monkeypatch):
    base = _isolated_db(monkeypatch, "export_bad_format")
    result = bibmatrix.export_entries("pdf", base / "x.pdf")
    assert "error" in result


def test_sanitize_payload_drops_unknown_fields_and_coerces_year(monkeypatch):
    _isolated_db(monkeypatch, "sanitize")
    entry = bibmatrix.add_entry({"authors": "Melo, S.", "year": "2017", "not_a_real_field": "x"})
    assert entry["year"] == 2017
    assert "not_a_real_field" not in entry
