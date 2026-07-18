"""
gogcli_client.py - Minimal Google Workspace CLI for ToneClaw.

Supported commands:
  gogcli calendar events list [--days 7] [--output json]
  gogcli drive files list [--mime <type>] [--output json]
  gogcli auth login --client-id <id> --client-secret <secret> --refresh-token <token> [--calendar-id primary]
  gogcli auth status
  gogcli --version
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


VERSION = "0.2.0"
CONFIG_DIR = Path.home() / ".toneclaw" / "google"
CONFIG_FILE = CONFIG_DIR / "config.json"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
TIMEOUT_SECONDS = 20
DEFAULT_CALENDAR_ID = "primary"


def _project_root() -> Path:
    env_root = os.environ.get("TONECLAW_ROOT")
    if env_root and Path(env_root).is_dir():
        return Path(env_root)
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[1]

    current = Path(sys.executable).resolve().parent
    for _ in range(8):
        if (current / ".env.local").is_file():
            return current
        if (current / "agent").is_dir() and (current / "src-tauri").is_dir():
            return current
        current = current.parent
    return Path.cwd()


def _load_dotenv() -> None:
    env_file = _project_root() / ".env.local"
    if not env_file.is_file():
        return
    try:
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_dotenv()


def _arg(args: list[str], flag: str, default: str | None = None) -> str | None:
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_google_client_from_credentials() -> dict[str, str]:
    source = _read_json(CREDENTIALS_FILE)
    bucket = {}
    if isinstance(source.get("installed"), dict):
        bucket = source["installed"]
    elif isinstance(source.get("web"), dict):
        bucket = source["web"]
    return {
        "client_id": str(bucket.get("client_id", "")).strip(),
        "client_secret": str(bucket.get("client_secret", "")).strip(),
    }


def _not_configured_message() -> str:
    return (
        "Google Workspace is not configured. Save a refresh token with "
        "gogcli auth login --client-id ... --client-secret ... --refresh-token ..."
    )


def _result(
    ok: bool,
    *,
    data: Any = None,
    configured: bool,
    reachable: bool,
    message: str = "",
    error: str = "",
) -> dict[str, Any]:
    return {
        "ok": ok,
        "configured": configured,
        "reachable": reachable,
        "message": message,
        "error": error,
        "data": data,
        "source": "google-workspace",
    }


def _emit(payload: dict[str, Any], exit_code: int = 0) -> None:
    print(json.dumps(payload, ensure_ascii=False))
    raise SystemExit(exit_code)


def _load_settings() -> dict[str, str]:
    stored = _read_json(CONFIG_FILE)
    creds = _load_google_client_from_credentials()
    return {
        "client_id": (
            os.environ.get("GOOGLE_CLIENT_ID")
            or str(stored.get("client_id", ""))
            or creds.get("client_id", "")
        ).strip(),
        "client_secret": (
            os.environ.get("GOOGLE_CLIENT_SECRET")
            or str(stored.get("client_secret", ""))
            or creds.get("client_secret", "")
        ).strip(),
        "refresh_token": (
            os.environ.get("GOOGLE_REFRESH_TOKEN")
            or str(stored.get("refresh_token", ""))
        ).strip(),
        "calendar_id": (
            os.environ.get("GOOGLE_CALENDAR_ID")
            or str(stored.get("calendar_id", ""))
            or DEFAULT_CALENDAR_ID
        ).strip(),
    }


def _refresh_access_token(settings: dict[str, str]) -> dict[str, Any]:
    client_id = settings.get("client_id", "").strip()
    client_secret = settings.get("client_secret", "").strip()
    refresh_token = settings.get("refresh_token", "").strip()

    configured = bool(client_id and refresh_token)
    if not configured:
        message = _not_configured_message()
        return _result(
            False,
            data=None,
            configured=False,
            reachable=False,
            error=message,
            message=message,
        )

    payload = {
        "client_id": client_id,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    if client_secret:
        payload["client_secret"] = client_secret

    try:
        response = requests.post(TOKEN_URL, data=payload, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        return _result(
            False,
            data=None,
            configured=True,
            reachable=False,
            error=f"Unable to reach Google OAuth token endpoint: {exc}",
            message="Google OAuth is configured but unreachable.",
        )

    try:
        body: Any = response.json()
    except ValueError:
        body = response.text.strip()

    if not response.ok:
        detail = ""
        if isinstance(body, dict):
            detail = str(body.get("error_description") or body.get("error") or "")
        if not detail:
            detail = str(body)[:300]
        return _result(
            False,
            data=None,
            configured=True,
            reachable=True,
            error=f"Google OAuth returned HTTP {response.status_code}: {detail}",
            message="Google OAuth token refresh failed.",
        )

    access_token = str(body.get("access_token", "")).strip() if isinstance(body, dict) else ""
    if not access_token:
        return _result(
            False,
            data=None,
            configured=True,
            reachable=True,
            error="Google OAuth response did not include an access token.",
            message="Google OAuth token refresh failed.",
        )

    return _result(
        True,
        data={
            "access_token": access_token,
            "expires_in": body.get("expires_in") if isinstance(body, dict) else None,
        },
        configured=True,
        reachable=True,
        message="Access token refreshed.",
    )


def _google_api_get(url: str, *, settings: dict[str, str], params: dict[str, Any]) -> dict[str, Any]:
    token_result = _refresh_access_token(settings)
    if not token_result["ok"]:
        return token_result

    token_payload = token_result.get("data", {})
    access_token = token_payload.get("access_token") if isinstance(token_payload, dict) else ""
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {access_token}",
    }

    try:
        response = requests.get(url, headers=headers, params=params, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        return _result(
            False,
            data=[],
            configured=True,
            reachable=False,
            error=f"Unable to reach Google API: {exc}",
            message="Google API is configured but unreachable.",
        )

    try:
        body: Any = response.json()
    except ValueError:
        body = response.text.strip()

    if not response.ok:
        detail = ""
        if isinstance(body, dict):
            error_info = body.get("error")
            if isinstance(error_info, dict):
                detail = str(error_info.get("message") or "")
            elif error_info:
                detail = str(error_info)
        if not detail:
            detail = str(body)[:300]
        return _result(
            False,
            data=[],
            configured=True,
            reachable=True,
            error=f"Google API returned HTTP {response.status_code}: {detail}",
            message="Google API request failed.",
        )

    return _result(True, data=body, configured=True, reachable=True, message="ok")


def _cmd_status() -> dict[str, Any]:
    settings = _load_settings()
    token_result = _refresh_access_token(settings)
    if not token_result["ok"]:
        token_result["data"] = {
            "calendar_id": settings.get("calendar_id", DEFAULT_CALENDAR_ID),
        }
        return token_result
    return _result(
        True,
        data={"calendar_id": settings.get("calendar_id", DEFAULT_CALENDAR_ID)},
        configured=True,
        reachable=True,
        message="Google Workspace reachable.",
    )


def _cmd_calendar_list(days: int) -> dict[str, Any]:
    settings = _load_settings()
    now = _dt.datetime.now(_dt.timezone.utc)
    end = now + _dt.timedelta(days=max(days, 1))
    url = CALENDAR_EVENTS_URL.format(calendar_id=quote(settings.get("calendar_id", DEFAULT_CALENDAR_ID), safe=""))
    result = _google_api_get(
        url,
        settings=settings,
        params={
            "singleEvents": "true",
            "orderBy": "startTime",
            "timeMin": now.isoformat().replace("+00:00", "Z"),
            "timeMax": end.isoformat().replace("+00:00", "Z"),
            "maxResults": 250,
        },
    )
    if not result["ok"]:
        return result
    payload = result.get("data", {})
    items = payload.get("items", []) if isinstance(payload, dict) else []
    if not isinstance(items, list):
        items = []
    return _result(True, data=items, configured=True, reachable=True, message="Calendar events loaded.")


def _cmd_drive_list(mime_type: str | None) -> dict[str, Any]:
    settings = _load_settings()
    clauses = ["trashed = false"]
    if mime_type:
        clauses.append(f"mimeType = '{mime_type}'")
    result = _google_api_get(
        DRIVE_FILES_URL,
        settings=settings,
        params={
            "q": " and ".join(clauses),
            "orderBy": "modifiedTime desc",
            "pageSize": 50,
            "fields": "files(id,name,webViewLink,mimeType,modifiedTime)",
        },
    )
    if not result["ok"]:
        return result
    payload = result.get("data", {})
    items = payload.get("files", []) if isinstance(payload, dict) else []
    if not isinstance(items, list):
        items = []
    return _result(True, data=items, configured=True, reachable=True, message="Drive files loaded.")


def _cmd_auth_login(args: list[str]) -> dict[str, Any]:
    creds = _load_google_client_from_credentials()
    client_id = (_arg(args, "--client-id") or os.environ.get("GOOGLE_CLIENT_ID") or creds.get("client_id", "")).strip()
    client_secret = (
        _arg(args, "--client-secret")
        or os.environ.get("GOOGLE_CLIENT_SECRET")
        or creds.get("client_secret", "")
    ).strip()
    refresh_token = (_arg(args, "--refresh-token") or os.environ.get("GOOGLE_REFRESH_TOKEN") or "").strip()
    calendar_id = (_arg(args, "--calendar-id") or os.environ.get("GOOGLE_CALENDAR_ID") or DEFAULT_CALENDAR_ID).strip()

    if not client_id or not refresh_token:
        return _result(
            False,
            data=None,
            configured=False,
            reachable=False,
            error=_not_configured_message(),
            message=_not_configured_message(),
        )

    _write_json(
        CONFIG_FILE,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "calendar_id": calendar_id or DEFAULT_CALENDAR_ID,
        },
    )
    return _result(
        True,
        data={"calendar_id": calendar_id or DEFAULT_CALENDAR_ID},
        configured=True,
        reachable=False,
        message="Google Workspace configuration saved.",
    )


def main() -> None:
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"gogcli {VERSION} (ToneClaw Google Workspace client)")
        raise SystemExit(0)

    cmd = args[0]

    if cmd == "auth":
        sub = args[1] if len(args) > 1 else ""
        if sub == "login":
            _emit(_cmd_auth_login(args[2:]))
        if sub == "status":
            _emit(_cmd_status())
        _emit(
            _result(
                False,
                data=None,
                configured=False,
                reachable=False,
                error=f"Unknown auth command: {sub}",
                message=f"Unknown auth command: {sub}",
            ),
            exit_code=1,
        )

    if cmd == "calendar":
        days = 7
        raw_days = _arg(args, "--days")
        if raw_days not in (None, ""):
            try:
                days = int(raw_days)
            except ValueError:
                days = 7
        _emit(_cmd_calendar_list(days))

    if cmd == "drive":
        _emit(_cmd_drive_list(_arg(args, "--mime")))

    _emit(
        _result(
            False,
            data=None,
            configured=False,
            reachable=False,
            error=f"Unknown command: {cmd}",
            message=f"Unknown command: {cmd}",
        ),
        exit_code=1,
    )


if __name__ == "__main__":
    main()
