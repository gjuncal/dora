"""
bibmatrix.py - Structured bibliographic matrix for the mestrado track (WP-17).

Local SQLite database of critically-read sources with the fields required by
the dissertation (method, material, PFAS, functionalization, solvent, pH,
ionic strength, mechanism, limitations, usage decision, ...), plus BibTeX/CSV
export and optional Crossref auto-fill by DOI.

CLI (JSON in, JSON out on stdout, one line):
  bibmatrix add --data-b64 <b64json> [--auto]
  bibmatrix update --id <id> --data-b64 <b64json>
  bibmatrix get --id <id>
  bibmatrix delete --id <id>
  bibmatrix list [--material X] [--pfas X] [--metodo X] [--type X] [--status X] [--search X]
  bibmatrix mark-read --id <id>
  bibmatrix export --format bib|csv --output <path> [--ids id1,id2,...] [filters as in list]
  bibmatrix validate-doi --doi <doi>
  bibmatrix crossref-lookup --doi <doi>
"""
import sys
import os
import io
import csv
import json
import re
import time
import uuid
import base64
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


VERSION = "0.1.0"


def _project_root() -> Path:
    env = os.environ.get("TONECLAW_ROOT")
    if env:
        p = Path(env)
        if p.exists():
            return p
    return Path(__file__).resolve().parents[1]


PROJECT_ROOT = _project_root()
SOURCES_DIR = PROJECT_ROOT / "agent" / "sources"
MATRIX_DB = SOURCES_DIR / "matrix.db"

# Domain fields required by the dissertation matrix (section 14.8 of the
# mestrado context), on top of the identity/bibliographic fields.
DOMAIN_FIELDS = [
    "pfas",
    "material",
    "funcionalizacao",
    "metodo",
    "software",
    "nivel_teoria",
    "solvente",
    "ph",
    "forca_ionica",
    "energia",
    "capacidade",
    "cinetica",
    "mecanismo",
    "limitacoes",
    "dados_disponiveis",
    "relevancia",
    "citacoes_chave",
    "decisao_uso",
]

IDENTITY_FIELDS = ["citekey", "doi", "year", "type", "title", "authors", "venue"]

WORKFLOW_FIELDS = ["status_leitura", "source_id"]

ALL_TEXT_FIELDS = IDENTITY_FIELDS + DOMAIN_FIELDS + WORKFLOW_FIELDS

VALID_TYPES = {"article", "preprint", "patent", "other"}
VALID_STATUS = {"a_ler", "lendo", "lido", "descartado"}

# Fields that must be filled before an entry can move to status "lido" (the
# critical-reading template required by the WP).
MARK_READ_REQUIRED_FIELDS = ["metodo", "material", "pfas", "limitacoes", "decisao_uso"]

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)


def _ensure_dirs() -> None:
    SOURCES_DIR.mkdir(parents=True, exist_ok=True)


def _connect() -> sqlite3.Connection:
    _ensure_dirs()
    conn = sqlite3.connect(str(MATRIX_DB))
    domain_columns_sql = "".join(f"          {f} TEXT,\n" for f in DOMAIN_FIELDS)
    create_sql = (
        "CREATE TABLE IF NOT EXISTS entries (\n"
        "          id TEXT PRIMARY KEY,\n"
        "          citekey TEXT,\n"
        "          doi TEXT,\n"
        "          year INTEGER,\n"
        "          type TEXT,\n"
        "          title TEXT,\n"
        "          authors TEXT,\n"
        "          venue TEXT,\n"
        + domain_columns_sql
        + "          status_leitura TEXT NOT NULL DEFAULT 'a_ler',\n"
        "          source_id TEXT,\n"
        "          created_at REAL NOT NULL,\n"
        "          updated_at REAL NOT NULL\n"
        "        )"
    )
    conn.execute(create_sql)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_citekey ON entries(citekey)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_doi ON entries(doi)")
    conn.commit()
    return conn


def validate_doi(doi: str) -> bool:
    return bool(doi) and bool(DOI_RE.match(doi.strip()))


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c))


def _first_author_family(authors: str) -> str:
    if not authors:
        return "Unknown"
    first = authors.split(";")[0].strip()
    # Accept "Family, Given" (Crossref-style) or a bare name.
    family = first.split(",")[0].strip() if "," in first else first.split()[-1] if first else "Unknown"
    family = _strip_accents(family)
    family = re.sub(r"[^A-Za-z0-9]", "", family)
    return family or "Unknown"


def _citekey_base(authors: str, year: Any) -> str:
    y = str(year).strip() if year else "nd"
    return f"{_first_author_family(authors)}{y}"


def _unique_citekey(conn: sqlite3.Connection, base: str, exclude_id: str | None = None) -> str:
    candidate = base
    suffix_index = 0
    suffixes = "abcdefghijklmnopqrstuvwxyz"
    while True:
        query = "SELECT id FROM entries WHERE citekey = ?"
        params: list[Any] = [candidate]
        if exclude_id:
            query += " AND id != ?"
            params.append(exclude_id)
        row = conn.execute(query, params).fetchone()
        if row is None:
            return candidate
        if suffix_index >= len(suffixes):
            candidate = f"{base}{suffix_index}"
        else:
            candidate = f"{base}{suffixes[suffix_index]}"
        suffix_index += 1


def _row_to_dict(row: tuple, columns: list[str]) -> dict:
    return dict(zip(columns, row))


def _entries_columns(conn: sqlite3.Connection) -> list[str]:
    return [r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()]


def _sanitize_payload(data: dict) -> dict:
    """Keep only known fields; coerce year to int when present."""
    clean: dict[str, Any] = {}
    for key, value in (data or {}).items():
        if key not in ALL_TEXT_FIELDS and key != "year":
            continue
        clean[key] = value
    if "year" in clean and clean["year"] not in (None, ""):
        try:
            clean["year"] = int(clean["year"])
        except (TypeError, ValueError):
            clean["year"] = None
    if "type" in clean and clean["type"] not in VALID_TYPES:
        clean["type"] = clean.get("type") or "other"
    if "status_leitura" in clean and clean["status_leitura"] not in VALID_STATUS:
        clean.pop("status_leitura", None)
    return clean


def crossref_lookup(doi: str) -> dict:
    """Fetch basic metadata for a DOI from the Crossref REST API.

    Network is best-effort: any failure (offline, rate limited, unknown DOI)
    returns an {"error": ...} dict instead of raising, so callers can degrade
    to manual entry.
    """
    doi = (doi or "").strip()
    if not validate_doi(doi):
        return {"error": f"Invalid DOI format: {doi}"}

    import urllib.request
    import urllib.error

    url = f"https://api.crossref.org/works/{doi}"
    contact = os.environ.get("BIBMATRIX_CONTACT_EMAIL", "")
    ua = "toneclaw-bibmatrix/0.1"
    if contact:
        ua += f" (mailto:{contact})"
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {"error": f"Crossref lookup failed: {exc}"}

    message = payload.get("message", {})
    titles = message.get("title") or []
    title = titles[0] if titles else ""

    authors = []
    for author in message.get("author", []) or []:
        family = author.get("family", "").strip()
        given = author.get("given", "").strip()
        if not family and not given:
            continue
        authors.append(f"{family}, {given}" if given else family)
    authors_str = "; ".join(authors)

    year = None
    for date_key in ("published-print", "published-online", "published", "issued", "created"):
        date_parts = (message.get(date_key) or {}).get("date-parts")
        if date_parts and date_parts[0]:
            year = date_parts[0][0]
            break

    container = message.get("container-title") or []
    venue = container[0] if container else ""

    cr_type = str(message.get("type", ""))
    if cr_type in ("journal-article", "proceedings-article", "book-chapter"):
        our_type = "article"
    elif cr_type == "posted-content":
        our_type = "preprint"
    else:
        our_type = "other"

    return {
        "doi": message.get("DOI", doi).lower(),
        "title": title,
        "authors": authors_str,
        "year": year,
        "venue": venue,
        "type": our_type,
    }


def add_entry(data: dict, auto: bool = False) -> dict:
    payload = _sanitize_payload(data)

    if auto and payload.get("doi"):
        fetched = crossref_lookup(payload["doi"])
        if "error" not in fetched:
            for key, value in fetched.items():
                if not payload.get(key) and value:
                    payload[key] = value

    now = time.time()
    entry_id = uuid.uuid4().hex[:12]

    with _connect() as conn:
        base = payload.get("citekey") or _citekey_base(payload.get("authors", ""), payload.get("year"))
        citekey = _unique_citekey(conn, base)

        columns = _entries_columns(conn)
        row = {c: None for c in columns}
        row.update(payload)
        row["id"] = entry_id
        row["citekey"] = citekey
        if not row.get("status_leitura"):
            row["status_leitura"] = "a_ler"
        row["created_at"] = now
        row["updated_at"] = now

        placeholders = ", ".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO entries({', '.join(columns)}) VALUES ({placeholders})",
            [row.get(c) for c in columns],
        )
        conn.commit()
        return _row_to_dict(
            conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone(),
            columns,
        )


def update_entry(entry_id: str, data: dict) -> dict:
    payload = _sanitize_payload(data)
    with _connect() as conn:
        columns = _entries_columns(conn)
        existing = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if existing is None:
            return {"error": f"Unknown entry id: {entry_id}"}

        if "citekey" in payload and payload["citekey"]:
            payload["citekey"] = _unique_citekey(conn, payload["citekey"], exclude_id=entry_id)

        payload["updated_at"] = time.time()
        set_clause = ", ".join(f"{k} = ?" for k in payload)
        conn.execute(
            f"UPDATE entries SET {set_clause} WHERE id = ?",
            [*payload.values(), entry_id],
        )
        conn.commit()
        return _row_to_dict(
            conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone(),
            columns,
        )


def get_entry(entry_id: str) -> dict:
    with _connect() as conn:
        columns = _entries_columns(conn)
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown entry id: {entry_id}"}
        return _row_to_dict(row, columns)


def delete_entry(entry_id: str) -> dict:
    with _connect() as conn:
        row = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown entry id: {entry_id}"}
        conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        conn.commit()
        return {"deleted": entry_id}


def mark_read(entry_id: str) -> dict:
    with _connect() as conn:
        columns = _entries_columns(conn)
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            return {"error": f"Unknown entry id: {entry_id}"}
        entry = _row_to_dict(row, columns)

        missing = [f for f in MARK_READ_REQUIRED_FIELDS if not str(entry.get(f) or "").strip()]
        if missing:
            return {
                "error": "Cannot mark as read: missing required critical-reading fields",
                "missing": missing,
            }

        now = time.time()
        conn.execute(
            "UPDATE entries SET status_leitura = 'lido', updated_at = ? WHERE id = ?",
            (now, entry_id),
        )
        conn.commit()
        return _row_to_dict(
            conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone(),
            columns,
        )


def list_entries(
    material: str | None = None,
    pfas: str | None = None,
    metodo: str | None = None,
    entry_type: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict]:
    with _connect() as conn:
        columns = _entries_columns(conn)
        clauses = []
        params: list[Any] = []

        def _like(field: str, value: str):
            clauses.append(f"{field} LIKE ?")
            params.append(f"%{value}%")

        if material:
            _like("material", material)
        if pfas:
            _like("pfas", pfas)
        if metodo:
            _like("metodo", metodo)
        if entry_type:
            clauses.append("type = ?")
            params.append(entry_type)
        if status:
            clauses.append("status_leitura = ?")
            params.append(status)
        if search:
            clauses.append("(title LIKE ? OR authors LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM entries {where} ORDER BY citekey COLLATE NOCASE",
            params,
        ).fetchall()
        return [_row_to_dict(r, columns) for r in rows]


def _bib_escape(text: str) -> str:
    text = str(text or "")
    text = text.replace("\\", r"\textbackslash{}")
    for ch in "%&#_${}":
        text = text.replace(ch, "\\" + ch)
    return text


def _bib_entry_type(entry: dict) -> str:
    declared = entry.get("type") or "other"
    if declared == "article" and entry.get("venue"):
        return "article"
    if declared == "preprint":
        return "misc"
    return "misc"


def _to_bibtex(entries: list[dict]) -> str:
    blocks = []
    for entry in entries:
        entry_type = _bib_entry_type(entry)
        fields = {
            "author": _bib_escape(entry.get("authors") or ""),
            "title": _bib_escape(entry.get("title") or ""),
            "year": str(entry.get("year") or ""),
        }
        if entry_type == "article":
            fields["journal"] = _bib_escape(entry.get("venue") or "")
        elif entry.get("venue"):
            fields["howpublished"] = _bib_escape(entry.get("venue") or "")
        if entry.get("doi"):
            fields["doi"] = entry["doi"]
            fields["url"] = f"https://doi.org/{entry['doi']}"

        field_lines = ",\n".join(
            f"  {name} = {{{value}}}" for name, value in fields.items() if value
        )
        blocks.append(f"@{entry_type}{{{entry.get('citekey') or entry.get('id')},\n{field_lines}\n}}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


CSV_COLUMNS = ["id"] + IDENTITY_FIELDS + DOMAIN_FIELDS + WORKFLOW_FIELDS + ["created_at", "updated_at"]


def _to_csv(entries: list[dict]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for entry in entries:
        writer.writerow(entry)
    return buf.getvalue()


def export_entries(
    fmt: str,
    output: Path,
    ids: list[str] | None = None,
    **filters: Any,
) -> dict:
    fmt = (fmt or "").strip().lower()
    if fmt not in ("bib", "csv"):
        return {"error": f"Unknown export format: {fmt}"}

    entries = list_entries(**filters)
    if ids:
        wanted = set(ids)
        entries = [e for e in entries if e["id"] in wanted]

    content = _to_bibtex(entries) if fmt == "bib" else _to_csv(entries)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    return {"written": True, "path": str(output), "format": fmt, "count": len(entries)}


def _get_arg(args: list[str], flag: str, default: Any = None) -> Any:
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def _decode_data_b64(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        return json.loads(base64.b64decode(raw).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Invalid --data-b64 payload: {exc}") from exc


def _list_filters_from_args(args: list[str]) -> dict:
    return {
        "material": _get_arg(args, "--material"),
        "pfas": _get_arg(args, "--pfas"),
        "metodo": _get_arg(args, "--metodo"),
        "entry_type": _get_arg(args, "--type"),
        "status": _get_arg(args, "--status"),
        "search": _get_arg(args, "--search"),
    }


def main() -> None:
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"bibmatrix {VERSION} (ToneClaw local)")
        sys.exit(0)

    cmd = args[0]

    try:
        if cmd == "add":
            data = _decode_data_b64(_get_arg(args, "--data-b64"))
            auto = "--auto" in args
            print(json.dumps(add_entry(data, auto=auto), ensure_ascii=False))
            sys.exit(0)

        if cmd == "update":
            entry_id = _get_arg(args, "--id", "")
            data = _decode_data_b64(_get_arg(args, "--data-b64"))
            if not entry_id:
                print(json.dumps({"error": "Missing --id"}))
                sys.exit(1)
            print(json.dumps(update_entry(entry_id, data), ensure_ascii=False))
            sys.exit(0)

        if cmd == "get":
            entry_id = _get_arg(args, "--id", "")
            if not entry_id:
                print(json.dumps({"error": "Missing --id"}))
                sys.exit(1)
            print(json.dumps(get_entry(entry_id), ensure_ascii=False))
            sys.exit(0)

        if cmd == "delete":
            entry_id = _get_arg(args, "--id", "")
            if not entry_id:
                print(json.dumps({"error": "Missing --id"}))
                sys.exit(1)
            print(json.dumps(delete_entry(entry_id), ensure_ascii=False))
            sys.exit(0)

        if cmd == "mark-read":
            entry_id = _get_arg(args, "--id", "")
            if not entry_id:
                print(json.dumps({"error": "Missing --id"}))
                sys.exit(1)
            print(json.dumps(mark_read(entry_id), ensure_ascii=False))
            sys.exit(0)

        if cmd == "list":
            filters = _list_filters_from_args(args)
            print(json.dumps(list_entries(**filters), ensure_ascii=False))
            sys.exit(0)

        if cmd == "export":
            fmt = _get_arg(args, "--format", "bib")
            output = _get_arg(args, "--output", "")
            ids_raw = _get_arg(args, "--ids", "")
            ids = [i.strip() for i in ids_raw.split(",") if i.strip()] if ids_raw else None
            if not output:
                print(json.dumps({"error": "Missing --output"}))
                sys.exit(1)
            filters = _list_filters_from_args(args)
            result = export_entries(fmt, Path(output), ids=ids, **filters)
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(0 if "error" not in result else 1)

        if cmd == "validate-doi":
            doi = _get_arg(args, "--doi", "")
            print(json.dumps({"doi": doi, "valid": validate_doi(doi)}))
            sys.exit(0)

        if cmd == "crossref-lookup":
            doi = _get_arg(args, "--doi", "")
            print(json.dumps(crossref_lookup(doi), ensure_ascii=False))
            sys.exit(0)

    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
