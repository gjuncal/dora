"""
gogcli.py - Stub for Google Workspace CLI (Calendar + Drive).

Expected call shapes (matching gogcli.ts):
  gogcli calendar events list [--days 7] [--output json]
  gogcli drive files list [--mime <type>] [--output json]
  gogcli auth login
  gogcli --version

Returns empty results until Google OAuth credentials are configured.
Place credentials.json in ~/.toneclaw/google/ and run: gogcli auth login
"""
import sys
import json
import os

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

CREDENTIALS_DIR = os.path.join(os.path.expanduser("~"), ".toneclaw", "google")
CREDENTIALS_FILE = os.path.join(CREDENTIALS_DIR, "credentials.json")

NOT_CONFIGURED_MSG = (
    "gogcli is not configured. Place credentials.json in "
    f"{CREDENTIALS_DIR} and run: gogcli auth login"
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
        print("gogcli 0.1.0 (ToneClaw local stub)")
        sys.exit(0)

    cmd = args[0]

    # ── calendar ──────────────────────────────────────────────────────────────
    if cmd == "calendar":
        # Accepts: calendar events list [--days N] [--output json]
        # Also tolerates plain: calendar list [--output json] (legacy)
        sub = args[1] if len(args) > 1 else ""
        if sub == "events" or sub == "list":
            print(json.dumps([]))
            sys.exit(0)
        # Unknown calendar subcommand — still return empty list, not an error
        print(json.dumps([]))
        sys.exit(0)

    # ── drive ─────────────────────────────────────────────────────────────────
    if cmd == "drive":
        # Accepts: drive files list [--mime <type>] [--output json]
        print(json.dumps([]))
        sys.exit(0)

    # ── auth ──────────────────────────────────────────────────────────────────
    if cmd == "auth":
        print(json.dumps({"status": "not_configured", "message": NOT_CONFIGURED_MSG}))
        sys.exit(0)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
