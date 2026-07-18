"""
evalclaw.py - Offline evaluation harness for ToneClaw routing, tools, safety, and RAG.

Commands:
  evalclaw run --cases agent/evals/baseline.jsonl
  evalclaw role-behavior --cases agent/evals/role_behavior.jsonl --model <tag> [--model <tag> ...]
                         [--output docs/EVAL_ROLE_BEHAVIOR.md] [--timeout 90]
    WP-30: real chat() calls (one Ollama request per case) checking role/model behavior against
    concrete assertions (tool-call presence, no infinite tool-failure loop, response content).
    Slow by design -- run on demand, not part of `npm run sanity`.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

from picoclaw_core.telemetry.evals import run_eval_file
from picoclaw_core.telemetry.evals import baseline_summary, load_eval_cases, write_baseline_report
from picoclaw_core.telemetry.role_evals import (
    load_role_eval_cases,
    run_role_eval_suite,
    write_role_eval_report,
)

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


def _print_json(payload: dict) -> None:
    """print(), but safe on a Windows console using a legacy codepage (cp1252 etc.) that can't
    represent every Unicode character a real model response might contain (e.g. an emoji) --
    this crashed a real role-behavior eval run mid-report with UnicodeEncodeError. Falls back to
    writing UTF-8 bytes directly to stdout, replacing anything the terminal truly can't show.
    """
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        print(text)
    except UnicodeEncodeError:
        sys.stdout.buffer.write(text.encode("utf-8", errors="replace") + b"\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evalclaw")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--cases", required=True)

    baseline_parser = subparsers.add_parser("baseline")
    baseline_parser.add_argument("--cases", required=True)
    baseline_parser.add_argument("--output", default="docs/EVAL_BASELINE.md")
    baseline_parser.add_argument("--mode", default="offline")
    baseline_parser.add_argument("--model", action="append", default=[])

    role_parser = subparsers.add_parser("role-behavior")
    role_parser.add_argument("--cases", required=True)
    role_parser.add_argument("--model", action="append", default=[], required=True)
    role_parser.add_argument("--output", default="docs/EVAL_ROLE_BEHAVIOR.md")
    role_parser.add_argument("--timeout", type=int, default=90)

    args = parser.parse_args(argv)
    if args.command == "run":
        summary = run_eval_file(args.cases)
        _print_json(summary)
        return 0 if summary["failed"] == 0 else 1

    if args.command == "baseline":
        cases = load_eval_cases(args.cases)
        summary = baseline_summary(
            cases,
            mode=args.mode,
            models=args.model or ["offline-heuristic"],
            estimated_cost_usd=0.0 if args.mode == "offline" else 0.0,
        )
        report = write_baseline_report(summary, args.output)
        out = dict(summary)
        out["report"] = report
        _print_json(out)
        return 0 if summary["failed"] == 0 else 1

    if args.command == "role-behavior":
        cases = load_role_eval_cases(args.cases)
        if not cases:
            print(json.dumps({"error": f"No eval cases found at {args.cases}"}))
            return 1
        repo_root = pathlib.Path(__file__).resolve().parent.parent
        picoclaw_script = str(repo_root / "scripts" / "picoclaw.py")
        summary = run_role_eval_suite(
            cases, args.model, base_env=dict(os.environ), picoclaw_script=picoclaw_script,
            timeout=args.timeout,
        )
        report = write_role_eval_report(summary, args.output)
        out = dict(summary)
        out["report"] = report
        _print_json(out)
        total_failed = sum(m["failed"] for m in summary["models"].values())
        return 0 if total_failed == 0 else 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
