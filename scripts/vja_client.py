"""
vja_client.py - Vikunja task management CLI for ToneClaw.

Supported commands:
  vja ls [--json] [--project <id>]
  vja projects [--json]
  vja add <title> --project <id> [--priority <n>] [--description <text>] [--due <date>]
  vja done <task_id>
  vja get <task_id>
  vja update <task_id> [--title <text>] [--priority <n>] [--description <text>] [--due <date>] [--done true|false]
  vja configure --url <url> --token <token>
  vja status [--json]
  vja --version
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
from pathlib import Path
from typing import Any

import requests

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


VERSION = "0.2.0"
CONFIG_DIR = Path.home() / ".toneclaw" / "vja"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_API_URL = "http://localhost:3456/api/v1"
TIMEOUT_SECONDS = 20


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


def _normalize_api_url(value: str) -> str:
    url = (value or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.endswith("/api/v1"):
        url += "/api/v1"
    return url


def _not_configured_message() -> str:
    return (
        "Vikunja is not configured. Run: "
        "vja configure --url http://localhost:3456/api/v1 --token YOUR_TOKEN"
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
        "source": "vikunja",
    }


def _emit(payload: dict[str, Any], exit_code: int = 0) -> None:
    print(json.dumps(payload, ensure_ascii=False))
    raise SystemExit(exit_code)


def _load_settings() -> dict[str, str]:
    stored = _read_json(CONFIG_FILE)
    api_url = _normalize_api_url(
        os.environ.get("VIKUNJA_API_URL")
        or str(stored.get("api_url", ""))
        or DEFAULT_API_URL
    )
    token = (
        os.environ.get("VIKUNJA_TOKEN")
        or str(stored.get("token", ""))
    ).strip()
    return {
        "api_url": api_url,
        "token": token,
    }


def _normalize_due_date(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        parsed = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = _dt.datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    return parsed.astimezone(_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _request(
    method: str,
    path: str,
    *,
    settings: dict[str, str],
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    api_url = settings.get("api_url", "").strip()
    token = settings.get("token", "").strip()
    configured = bool(api_url and token)
    if not configured:
        message = _not_configured_message()
        return _result(
            False,
            data=[],
            configured=False,
            reachable=False,
            error=message,
            message=message,
        )

    url = f"{api_url.rstrip('/')}{path}"
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }

    try:
        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=payload,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        return _result(
            False,
            data=[],
            configured=True,
            reachable=False,
            error=f"Unable to reach Vikunja at {api_url}: {exc}",
            message="Vikunja is configured but unreachable.",
        )

    try:
        body: Any = response.json()
    except ValueError:
        body = response.text.strip()

    if not response.ok:
        detail = ""
        if isinstance(body, dict):
            detail = str(body.get("message") or body.get("error") or "")
        if not detail:
            detail = str(body)[:300]
        return _result(
            False,
            data=[],
            configured=True,
            reachable=True,
            error=f"Vikunja API returned HTTP {response.status_code}: {detail}",
            message="Vikunja request failed.",
        )

    return _result(
        True,
        data=body,
        configured=True,
        reachable=True,
        message="ok",
    )


def _cmd_status() -> dict[str, Any]:
    settings = _load_settings()
    info = _request("GET", "/info", settings=settings)
    if info["ok"]:
        payload = info.get("data", {})
        return _result(
            True,
            data={
                "api_url": settings.get("api_url", ""),
                "version": payload.get("version") if isinstance(payload, dict) else "",
            },
            configured=True,
            reachable=True,
            message="Vikunja reachable.",
        )
    info["data"] = {
        "api_url": settings.get("api_url", ""),
    }
    return info


def _cmd_projects() -> dict[str, Any]:
    settings = _load_settings()
    result = _request("GET", "/projects", settings=settings)
    if not result["ok"]:
        return result
    data = result.get("data", [])
    if not isinstance(data, list):
        data = []
    return _result(True, data=data, configured=True, reachable=True, message="Projects loaded.")


def _cmd_ls(project_id: str | None) -> dict[str, Any]:
    settings = _load_settings()
    path = f"/projects/{project_id}/tasks" if project_id else "/tasks"
    result = _request("GET", path, settings=settings)
    if not result["ok"]:
        return result
    data = result.get("data", [])
    if not isinstance(data, list):
        data = []
    return _result(True, data=data, configured=True, reachable=True, message="Tasks loaded.")


def _cmd_add(args: list[str]) -> dict[str, Any]:
    title = args[1] if len(args) > 1 else ""
    settings = _load_settings()
    if not title.strip():
        return _result(
            False,
            data=None,
            configured=bool(settings.get("token")),
            reachable=False,
            error="Missing task title.",
            message="Missing task title.",
        )

    project_id = _arg(args, "--project", "")
    if not project_id:
        return _result(
            False,
            data=None,
            configured=bool(settings.get("token")),
            reachable=False,
            error="Missing --project <id>.",
            message="Task creation requires a Vikunja project id.",
        )

    payload: dict[str, Any] = {"title": title}
    priority = _arg(args, "--priority")
    if priority not in (None, ""):
        try:
            payload["priority"] = int(priority)
        except ValueError:
            pass
    description = _arg(args, "--description", "")
    if description:
        payload["description"] = description
    due = _normalize_due_date(_arg(args, "--due", "") or "")
    if due:
        payload["due_date"] = due

    result = _request("PUT", f"/projects/{project_id}/tasks", settings=settings, payload=payload)
    if not result["ok"]:
        return result
    return _result(
        True,
        data=result.get("data"),
        configured=True,
        reachable=True,
        message="Task created.",
    )


def _cmd_done(task_id: str) -> dict[str, Any]:
    settings = _load_settings()
    if not str(task_id or "").strip():
        return _result(
            False,
            data=None,
            configured=bool(settings.get("token")),
            reachable=False,
            error="Missing task id.",
            message="Missing task id.",
        )

    current = _request("GET", f"/tasks/{task_id}", settings=settings)
    if not current["ok"]:
        return current

    task = current.get("data", {})
    if not isinstance(task, dict):
        return _result(
            False,
            data=None,
            configured=True,
            reachable=True,
            error="Unexpected Vikunja task payload.",
            message="Unexpected Vikunja task payload.",
        )

    task["done"] = True
    result = _request("POST", f"/tasks/{task_id}", settings=settings, payload=task)
    if not result["ok"]:
        return result
    return _result(
        True,
        data=result.get("data"),
        configured=True,
        reachable=True,
        message="Task marked as done.",
    )


def _cmd_get(task_id: str) -> dict[str, Any]:
    settings = _load_settings()
    if not str(task_id or "").strip():
        return _result(
            False,
            data=None,
            configured=bool(settings.get("token")),
            reachable=False,
            error="Missing task id.",
            message="Missing task id.",
        )
    return _request("GET", f"/tasks/{task_id}", settings=settings)


def _cmd_update(task_id: str, args: list[str]) -> dict[str, Any]:
    """WP-14: update title/priority/description/due_date/done on an existing task.
    Reads the current task first (Vikunja's API expects the full task body on POST), merges
    only the fields explicitly passed, then writes it back.
    """
    settings = _load_settings()
    if not str(task_id or "").strip():
        return _result(
            False,
            data=None,
            configured=bool(settings.get("token")),
            reachable=False,
            error="Missing task id.",
            message="Missing task id.",
        )

    current = _request("GET", f"/tasks/{task_id}", settings=settings)
    if not current["ok"]:
        return current
    task = current.get("data", {})
    if not isinstance(task, dict):
        return _result(
            False,
            data=None,
            configured=True,
            reachable=True,
            error="Unexpected Vikunja task payload.",
            message="Unexpected Vikunja task payload.",
        )

    title = _arg(args, "--title")
    if title is not None:
        task["title"] = title
    description = _arg(args, "--description")
    if description is not None:
        task["description"] = description
    priority = _arg(args, "--priority")
    if priority is not None:
        try:
            task["priority"] = int(priority)
        except ValueError:
            pass
    due = _arg(args, "--due")
    if due is not None:
        task["due_date"] = _normalize_due_date(due) if due else ""
    done = _arg(args, "--done")
    if done is not None:
        task["done"] = done.strip().lower() in ("1", "true", "yes")

    result = _request("POST", f"/tasks/{task_id}", settings=settings, payload=task)
    if not result["ok"]:
        return result
    return _result(
        True,
        data=result.get("data"),
        configured=True,
        reachable=True,
        message="Task updated.",
    )


def _cmd_configure(url: str | None, token: str | None) -> dict[str, Any]:
    api_url = _normalize_api_url(url or "")
    auth_token = (token or "").strip()
    if not api_url or not auth_token:
        return _result(
            False,
            data=None,
            configured=False,
            reachable=False,
            error="Both --url and --token are required.",
            message="Both --url and --token are required.",
        )
    _write_json(CONFIG_FILE, {"api_url": api_url, "token": auth_token})
    return _result(
        True,
        data={"api_url": api_url},
        configured=True,
        reachable=False,
        message="Configuration saved.",
    )


def main() -> None:
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"vja {VERSION} (ToneClaw Vikunja client)")
        raise SystemExit(0)

    cmd = args[0]

    if cmd == "status":
        _emit(_cmd_status())

    if cmd == "projects":
        _emit(_cmd_projects())

    if cmd == "ls":
        _emit(_cmd_ls(_arg(args, "--project")))

    if cmd == "add":
        _emit(_cmd_add(args))

    if cmd == "done":
        task_id = args[1] if len(args) > 1 else ""
        _emit(_cmd_done(task_id))

    if cmd == "get":
        task_id = args[1] if len(args) > 1 else ""
        _emit(_cmd_get(task_id))

    if cmd == "update":
        task_id = args[1] if len(args) > 1 else ""
        _emit(_cmd_update(task_id, args))

    if cmd == "configure":
        _emit(_cmd_configure(_arg(args, "--url"), _arg(args, "--token")))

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
