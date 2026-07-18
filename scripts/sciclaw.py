#!/usr/bin/env python3
"""
sciclaw.py - ToneClaw scientific toolchain CLI (Hermes/Claw masters-thesis axis).

WP-24: mandatory provenance for every scientific artifact. WP-25: robust parsers for QE/LAMMPS
outputs with an honest convergence/validity status. WP-26: a calculation database that tracks
each calculation's formal state from planning to citation in the dissertation, linked to (but
independent of) provenance records. WP-27: traceable reports/figures built from the calculation
database. Future WP-23 adds QE input generation to sciclaw_core/ and this CLI.

Commands:
  sciclaw prov record --kind calculation --generator-script path.py
                       [--software ... --software-version ... --project-version ...
                        --hardware-json '{...}' --params-json '{...}'
                        --input path --output path --status ... --wall-time 12.3 --seed 42
                        --parent-id id1 --parent-id id2 --excluded-reason "" --notes "..." --db path]
  sciclaw prov list   [--kind calculation] [--limit 100] [--db path]
  sciclaw prov get    <id> [--db path]
  sciclaw prov verify <id> [--db path]
  sciclaw prov chain  <id> [--db path]
  sciclaw prov export [--format json|csv] [--kind calculation] [--db path]

  sciclaw parse qe-pw       <output_file> [--record --parent-id <calc_prov_id>
                             --project-version ... --notes "..." --db path]
  sciclaw parse lammps-log  <log_file>    [--record --parent-id <calc_prov_id>
                             --project-version ... --notes "..." --db path]

  sciclaw calc add    --label ... [--molecula ... --protonacao ... --material ... --terminacao ...
                       --sitio ... --orientacao ... --carga ... --celula ...
                       --codigo ... --funcional ... --cutoffs ... --kmesh ... --dispersao ...
                       --state planejado --prov-input-id ... --cluster-job-id ... --notes "..."
                       --db path --prov-db path]
  sciclaw calc update <id> [--cluster-job-id ... --prov-input-id ... --used-in-dissertation
                       --notes "..." --db path --prov-db path]
  sciclaw calc transition <id> --to-state ... [--prov-output-id ... --analysis-id id (repeatable)
                       --energy-ev ... --converged --cluster-job-id ... --justification "..."
                       --db path --prov-db path]
  sciclaw calc list   [--state ...] [--limit 1000] [--db path]
  sciclaw calc board  [--db path]
  sciclaw calc export [--format json|csv] [--state ...] [--db path]
  sciclaw calc import-csv <csv_file> [--db path --prov-db path]

  sciclaw report generate --kind adsorption_table [--db path --prov-db path --out-dir path --record]
  sciclaw report generate --kind progress         [--db path --prov-db path --out-dir path --record]
  sciclaw report generate --kind convergence --calc-id id (repeatable, >=2)
                       [--x-field cutoffs --title ... --out path.svg --db path --prov-db path --record]
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from sciclaw_core.provenance import ProvenanceError, ProvenanceStore  # type: ignore  # noqa: E402
from sciclaw_core.parsers.qe_pw import parse_pw_output  # type: ignore  # noqa: E402
from sciclaw_core.parsers.lammps_log import parse_lammps_log  # type: ignore  # noqa: E402
from sciclaw_core.calcdb import CalcDB, CalcDBError, SYSTEM_AXES, METHOD_FIELDS  # type: ignore  # noqa: E402
from sciclaw_core.report import (  # type: ignore  # noqa: E402
    ReportError,
    generate_adsorption_table,
    generate_convergence_figure,
    generate_progress_report,
)
import sciclaw_core.parsers.qe_pw as _qe_pw_module  # type: ignore  # noqa: E402
import sciclaw_core.parsers.lammps_log as _lammps_log_module  # type: ignore  # noqa: E402
import sciclaw_core.report as _report_module  # type: ignore  # noqa: E402

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

DEFAULT_DB = str(pathlib.Path(__file__).resolve().parent.parent / "agent" / "science" / "provenance.db")
DEFAULT_CALC_DB = str(pathlib.Path(__file__).resolve().parent.parent / "agent" / "science" / "calculations.db")
DEFAULT_REPORTS_DIR = str(pathlib.Path(__file__).resolve().parent.parent / "agent" / "science" / "reports")


def _store(db: str) -> ProvenanceStore:
    return ProvenanceStore(db or DEFAULT_DB)


def _calc_store(db: str, prov_db: str) -> CalcDB:
    return CalcDB(db or DEFAULT_CALC_DB, prov_store=_store(prov_db))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sciclaw")
    subparsers = parser.add_subparsers(dest="command")

    prov_parser = subparsers.add_parser("prov")
    prov_subparsers = prov_parser.add_subparsers(dest="prov_command")

    record_parser = prov_subparsers.add_parser("record")
    record_parser.add_argument("--kind", required=True, choices=["structure", "input", "calculation", "analysis", "figure"])
    record_parser.add_argument("--generator-script", required=True)
    record_parser.add_argument("--software", default="")
    record_parser.add_argument("--software-version", default="")
    record_parser.add_argument("--project-version", default="")
    record_parser.add_argument("--hardware-json", default="{}")
    record_parser.add_argument("--params-json", default="{}")
    record_parser.add_argument("--input", default="", dest="input_path")
    record_parser.add_argument("--output", default="", dest="output_path")
    record_parser.add_argument("--status", default="")
    record_parser.add_argument("--wall-time", type=float, default=None, dest="wall_time_s")
    record_parser.add_argument("--seed", type=int, default=None)
    record_parser.add_argument("--parent-id", action="append", default=[], dest="parent_ids")
    record_parser.add_argument("--excluded-reason", default="")
    record_parser.add_argument("--notes", default="")
    record_parser.add_argument("--db", default="")

    list_parser = prov_subparsers.add_parser("list")
    list_parser.add_argument("--kind", default="")
    list_parser.add_argument("--limit", type=int, default=100)
    list_parser.add_argument("--db", default="")

    get_parser = prov_subparsers.add_parser("get")
    get_parser.add_argument("id")
    get_parser.add_argument("--db", default="")

    verify_parser = prov_subparsers.add_parser("verify")
    verify_parser.add_argument("id")
    verify_parser.add_argument("--db", default="")

    chain_parser = prov_subparsers.add_parser("chain")
    chain_parser.add_argument("id")
    chain_parser.add_argument("--db", default="")

    export_parser = prov_subparsers.add_parser("export")
    export_parser.add_argument("--format", default="json", choices=["json", "csv"])
    export_parser.add_argument("--kind", default="")
    export_parser.add_argument("--db", default="")

    parse_parser = subparsers.add_parser("parse")
    parse_subparsers = parse_parser.add_subparsers(dest="parse_command")

    for name in ("qe-pw", "lammps-log"):
        p = parse_subparsers.add_parser(name)
        p.add_argument("output_file")
        p.add_argument("--record", action="store_true", help="also write a WP-24 analysis provenance record")
        p.add_argument("--parent-id", action="append", default=[], dest="parent_ids", help="calculation prov id(s) this analysis belongs to")
        p.add_argument("--project-version", default="")
        p.add_argument("--notes", default="")
        p.add_argument("--db", default="")

    calc_parser = subparsers.add_parser("calc")
    calc_subparsers = calc_parser.add_subparsers(dest="calc_command")

    add_parser = calc_subparsers.add_parser("add")
    add_parser.add_argument("--label", required=True)
    for axis in SYSTEM_AXES:
        add_parser.add_argument(f"--{axis}", default="", dest=f"sys_{axis}")
    for field_name in METHOD_FIELDS:
        add_parser.add_argument(f"--{field_name}", default="", dest=f"method_{field_name}")
    add_parser.add_argument("--state", default="planejado")
    add_parser.add_argument("--prov-input-id", default="")
    add_parser.add_argument("--cluster-job-id", default="")
    add_parser.add_argument("--notes", default="")
    add_parser.add_argument("--db", default="")
    add_parser.add_argument("--prov-db", default="")

    update_parser = calc_subparsers.add_parser("update")
    update_parser.add_argument("id")
    update_parser.add_argument("--cluster-job-id", default=None)
    update_parser.add_argument("--prov-input-id", default=None)
    update_parser.add_argument("--used-in-dissertation", action="store_true", default=None)
    update_parser.add_argument("--notes", default=None)
    update_parser.add_argument("--db", default="")
    update_parser.add_argument("--prov-db", default="")

    transition_parser = calc_subparsers.add_parser("transition")
    transition_parser.add_argument("id")
    transition_parser.add_argument("--to-state", required=True)
    transition_parser.add_argument("--prov-output-id", default=None)
    transition_parser.add_argument("--analysis-id", action="append", default=[], dest="analysis_ids")
    transition_parser.add_argument("--energy-ev", type=float, default=None)
    transition_parser.add_argument("--converged", action="store_true", default=None)
    transition_parser.add_argument("--cluster-job-id", default=None)
    transition_parser.add_argument("--justification", default="")
    transition_parser.add_argument("--db", default="")
    transition_parser.add_argument("--prov-db", default="")

    calc_list_parser = calc_subparsers.add_parser("list")
    calc_list_parser.add_argument("--state", default="")
    calc_list_parser.add_argument("--limit", type=int, default=1000)
    calc_list_parser.add_argument("--db", default="")
    calc_list_parser.add_argument("--prov-db", default="")

    board_parser = calc_subparsers.add_parser("board")
    board_parser.add_argument("--db", default="")
    board_parser.add_argument("--prov-db", default="")

    calc_export_parser = calc_subparsers.add_parser("export")
    calc_export_parser.add_argument("--format", default="csv", choices=["json", "csv"])
    calc_export_parser.add_argument("--state", default="")
    calc_export_parser.add_argument("--db", default="")
    calc_export_parser.add_argument("--prov-db", default="")

    import_csv_parser = calc_subparsers.add_parser("import-csv")
    import_csv_parser.add_argument("csv_file")
    import_csv_parser.add_argument("--db", default="")
    import_csv_parser.add_argument("--prov-db", default="")

    report_parser = subparsers.add_parser("report")
    report_subparsers = report_parser.add_subparsers(dest="report_command")

    generate_parser = report_subparsers.add_parser("generate")
    generate_parser.add_argument("--kind", required=True, choices=["adsorption_table", "convergence", "progress"])
    generate_parser.add_argument("--calc-id", action="append", default=[], dest="calc_ids")
    generate_parser.add_argument("--x-field", default="cutoffs")
    generate_parser.add_argument("--title", default="Convergencia")
    generate_parser.add_argument("--out", default="")
    generate_parser.add_argument("--out-dir", default="")
    generate_parser.add_argument("--record", action="store_true")
    generate_parser.add_argument("--project-version", default="")
    generate_parser.add_argument("--db", default="")
    generate_parser.add_argument("--prov-db", default="")

    return parser


def _run_parse_command(args: argparse.Namespace) -> int:
    try:
        if args.parse_command == "qe-pw":
            result = parse_pw_output(args.output_file)
            generator_script = _qe_pw_module.__file__
            status = result.get("termination_reason", "")
        elif args.parse_command == "lammps-log":
            result = parse_lammps_log(args.output_file)
            generator_script = _lammps_log_module.__file__
            status = "finished" if result.get("all_runs_finished") else "unfinished"
        else:
            return 1
    except FileNotFoundError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    response: dict = {"ok": True, "result": result}
    if args.record:
        try:
            store = _store(args.db)
            rec = store.record(
                kind="analysis",
                generator_script=generator_script,
                project_version=args.project_version,
                params=result,
                output_path=args.output_file,
                status=status,
                parent_ids=args.parent_ids,
                notes=args.notes,
            )
            response["provenance_record"] = rec.to_dict()
        except ProvenanceError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1

    print(json.dumps(response, ensure_ascii=False))
    return 0


def _import_csv_rows(calc_db: CalcDB, csv_file: str) -> list[dict]:
    results = []
    with open(csv_file, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            system = {axis: row.get(axis, "") for axis in SYSTEM_AXES}
            method = {field_name: row.get(field_name, "") for field_name in METHOD_FIELDS}
            rec = calc_db.add(
                label=row.get("label", ""),
                system=system,
                method=method,
                state=row.get("state") or "planejado",
                prov_input_id=row.get("prov_input_id", ""),
                cluster_job_id=row.get("cluster_job_id", ""),
                notes=row.get("notes", ""),
            )
            results.append(rec.to_dict())
    return results


def _run_calc_command(args: argparse.Namespace) -> int:
    try:
        if args.calc_command == "add":
            calc_db = _calc_store(args.db, args.prov_db)
            system = {axis: getattr(args, f"sys_{axis}") for axis in SYSTEM_AXES}
            method = {field_name: getattr(args, f"method_{field_name}") for field_name in METHOD_FIELDS}
            rec = calc_db.add(
                label=args.label,
                system=system,
                method=method,
                state=args.state,
                prov_input_id=args.prov_input_id,
                cluster_job_id=args.cluster_job_id,
                notes=args.notes,
            )
            print(json.dumps({"ok": True, "record": rec.to_dict()}, ensure_ascii=False))
            return 0

        if args.calc_command == "update":
            calc_db = _calc_store(args.db, args.prov_db)
            rec = calc_db.update(
                args.id,
                cluster_job_id=args.cluster_job_id,
                prov_input_id=args.prov_input_id,
                used_in_dissertation=args.used_in_dissertation,
                notes=args.notes,
            )
            print(json.dumps({"ok": True, "record": rec.to_dict()}, ensure_ascii=False))
            return 0

        if args.calc_command == "transition":
            calc_db = _calc_store(args.db, args.prov_db)
            rec = calc_db.transition(
                args.id,
                args.to_state,
                prov_output_id=args.prov_output_id,
                analysis_ids=args.analysis_ids,
                energy_ev=args.energy_ev,
                converged=args.converged,
                cluster_job_id=args.cluster_job_id,
                justification=args.justification,
            )
            print(json.dumps({"ok": True, "record": rec.to_dict()}, ensure_ascii=False))
            return 0

        if args.calc_command == "list":
            calc_db = _calc_store(args.db, args.prov_db)
            records = calc_db.list(state=args.state or None, limit=args.limit)
            print(json.dumps({"ok": True, "records": [r.to_dict() for r in records]}, ensure_ascii=False))
            return 0

        if args.calc_command == "board":
            calc_db = _calc_store(args.db, args.prov_db)
            print(json.dumps({"ok": True, "board": calc_db.board()}, ensure_ascii=False))
            return 0

        if args.calc_command == "export":
            calc_db = _calc_store(args.db, args.prov_db)
            output = calc_db.export(fmt=args.format, state=args.state or None)
            print(output)
            return 0

        if args.calc_command == "import-csv":
            calc_db = _calc_store(args.db, args.prov_db)
            if not pathlib.Path(args.csv_file).is_file():
                print(json.dumps({"ok": False, "error": f"csv file not found: {args.csv_file}"}))
                return 1
            records = _import_csv_rows(calc_db, args.csv_file)
            print(json.dumps({"ok": True, "count": len(records), "records": records}, ensure_ascii=False))
            return 0
    except CalcDBError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    return 1


def _write_report_file(out_dir: str, prefix: str, extension: str) -> str:
    directory = pathlib.Path(out_dir or DEFAULT_REPORTS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / f"{prefix}_{int(time.time() * 1000)}.{extension}")


def _run_report_command(args: argparse.Namespace) -> int:
    if args.report_command != "generate":
        return 1

    try:
        calc_db = _calc_store(args.db, args.prov_db)
        prov_store = _store(args.prov_db)

        if args.kind == "adsorption_table":
            result = generate_adsorption_table(calc_db, prov_store=prov_store)
            out_path = args.out or _write_report_file(args.out_dir, "adsorption_table", "md")
            pathlib.Path(out_path).write_text(result["markdown"], encoding="utf-8")
            prov_kind = "analysis"
            generator_script = _report_module.__file__
        elif args.kind == "progress":
            result = generate_progress_report(calc_db)
            out_path = args.out or _write_report_file(args.out_dir, "progress", "md")
            pathlib.Path(out_path).write_text(result["markdown"], encoding="utf-8")
            prov_kind = "analysis"
            generator_script = _report_module.__file__
        elif args.kind == "convergence":
            out_path = args.out or _write_report_file(args.out_dir, "convergence", "svg")
            result = generate_convergence_figure(
                calc_db, args.calc_ids, out_path, x_field=args.x_field, title=args.title,
            )
            prov_kind = "figure"
            generator_script = _report_module.__file__
        else:
            return 1
    except (CalcDBError, ReportError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    response: dict = {"ok": True, "path": out_path, "result": result}

    if args.record:
        try:
            rec = prov_store.record(
                kind=prov_kind,
                generator_script=generator_script,
                project_version=args.project_version,
                output_path=out_path,
                status="generated",
                parent_ids=result.get("prov_parent_ids", []),
            )
            response["provenance_record"] = rec.to_dict()
        except ProvenanceError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1

    print(json.dumps(response, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "parse":
        if not getattr(args, "parse_command", None):
            parser.print_help()
            return 1
        return _run_parse_command(args)

    if args.command == "calc":
        if not getattr(args, "calc_command", None):
            parser.print_help()
            return 1
        return _run_calc_command(args)

    if args.command == "report":
        if not getattr(args, "report_command", None):
            parser.print_help()
            return 1
        return _run_report_command(args)

    if args.command != "prov" or not getattr(args, "prov_command", None):
        parser.print_help()
        return 1

    try:
        if args.prov_command == "record":
            try:
                hardware = json.loads(args.hardware_json)
                params = json.loads(args.params_json)
            except json.JSONDecodeError as exc:
                print(json.dumps({"ok": False, "error": f"invalid JSON: {exc}"}))
                return 1
            store = _store(args.db)
            rec = store.record(
                kind=args.kind,
                generator_script=args.generator_script,
                software=args.software,
                software_version=args.software_version,
                project_version=args.project_version,
                hardware=hardware,
                params=params,
                input_path=args.input_path,
                output_path=args.output_path,
                status=args.status,
                wall_time_s=args.wall_time_s,
                seed=args.seed,
                parent_ids=args.parent_ids,
                excluded_reason=args.excluded_reason,
                notes=args.notes,
            )
            print(json.dumps({"ok": True, "record": rec.to_dict()}, ensure_ascii=False))
            return 0

        if args.prov_command == "list":
            store = _store(args.db)
            records = store.list_records(kind=args.kind or None, limit=args.limit)
            print(json.dumps({"ok": True, "records": [r.to_dict() for r in records]}, ensure_ascii=False))
            return 0

        if args.prov_command == "get":
            store = _store(args.db)
            rec = store.get(args.id)
            if rec is None:
                print(json.dumps({"ok": False, "error": "record not found", "id": args.id}))
                return 1
            print(json.dumps({"ok": True, "record": rec.to_dict()}, ensure_ascii=False))
            return 0

        if args.prov_command == "verify":
            store = _store(args.db)
            report = store.verify(args.id)
            print(json.dumps({"ok": True, "report": report}, ensure_ascii=False))
            return 0 if report["ok"] else 1

        if args.prov_command == "chain":
            store = _store(args.db)
            chain = store.chain(args.id)
            print(json.dumps({"ok": True, "chain": [r.to_dict() for r in chain]}, ensure_ascii=False))
            return 0

        if args.prov_command == "export":
            store = _store(args.db)
            output = store.export(fmt=args.format, kind=args.kind or None)
            print(output)
            return 0
    except ProvenanceError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
