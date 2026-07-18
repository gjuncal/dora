"""
vja_stub.py - Stub for Vikunja task management CLI (vja).

Expected call shapes (matching vja.ts):
  vja ls [--json] [--project <id>]      → bare JSON array of tasks
  vja projects [--json]                  → bare JSON array of projects
  vja add <title> --project <id> [--priority <n>]
  vja done <task_id>
  vja configure --url <url> --token <token>
  vja --version

Returns empty results until a Vikunja instance is configured.
Run: vja configure --url http://localhost:3456/api/v1 --token YOUR_TOKEN
"""
import sys
import json

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

VJA_NOTE = (
    "vja is not configured. Run: "
    "vja configure --url http://localhost:3456/api/v1 --token YOUR_TOKEN"
)


def _arg(args: list, flag: str, default=None):
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def main():
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print("vja 0.1.0 (ToneClaw local stub)")
        sys.exit(0)

    cmd = args[0]

    # ── ls (task list) — used by vja.ts listTasks ────────────────────────────
    if cmd == "ls":
        print(json.dumps([]))
        sys.exit(0)

    # ── projects — used by vja.ts listProjects ────────────────────────────────
    if cmd == "projects":
        print(json.dumps([]))
        sys.exit(0)

    # ── add (create task) ─────────────────────────────────────────────────────
    if cmd == "add":
        print(json.dumps({"status": "not_configured", "message": VJA_NOTE}))
        sys.exit(0)

    # ── done (complete task) ──────────────────────────────────────────────────
    if cmd == "done":
        print(json.dumps({"status": "not_configured", "message": VJA_NOTE}))
        sys.exit(0)

    # ── configure ─────────────────────────────────────────────────────────────
    if cmd == "configure":
        print(json.dumps({"status": "not_configured", "message": VJA_NOTE}))
        sys.exit(0)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
