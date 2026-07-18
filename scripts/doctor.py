#!/usr/bin/env python3
"""
ToneClaw doctor: diagnose and fix basic local setup issues.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


ROOT = pathlib.Path(__file__).resolve().parent.parent
BINARIES_DIR = ROOT / "src-tauri" / "binaries"
TAURI_CONF = ROOT / "src-tauri" / "tauri.conf.json"
ENV_FILE = ROOT / ".env.local"


@dataclass
class CheckResult:
    name: str
    status: str
    message: str
    details: dict[str, Any]
    fix_applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "message": self.message,
            "details": self.details,
            "fix_applied": self.fix_applied,
        }


def _read_env_file(path: pathlib.Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _effective_env() -> dict[str, str]:
    env = dict(os.environ)
    env_from_file = _read_env_file(ENV_FILE)
    for k, v in env_from_file.items():
        env.setdefault(k, v)
    return env


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except OSError as exc:
        return 127, "", str(exc)
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"


def _status_rank(status: str) -> int:
    # error > warn > ok
    return {"ok": 0, "warn": 1, "error": 2}.get(status, 2)


def check_dirs(apply_fix: bool) -> CheckResult:
    required = [
        ROOT / "agent",
        ROOT / "agent" / "prompts",
        ROOT / "agent" / "history",
        ROOT / "agent" / "memory",
        ROOT / "src-tauri" / "binaries",
        ROOT / "build_sidecars" / "dist",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.exists()]
    created: list[str] = []

    if apply_fix and missing:
        for rel in missing:
            path = ROOT / rel
            path.mkdir(parents=True, exist_ok=True)
            created.append(rel)

    still_missing = [str(p.relative_to(ROOT)) for p in required if not p.exists()]
    if still_missing:
        return CheckResult(
            name="dirs",
            status="error",
            message="required directories are missing",
            details={"missing": still_missing, "created": created},
            fix_applied=bool(created),
        )

    return CheckResult(
        name="dirs",
        status="ok",
        message="required directories are present",
        details={"created": created},
        fix_applied=bool(created),
    )


def check_env() -> CheckResult:
    env = _effective_env()
    required = [
        "OLLAMA_BASE_URL",
        "OLLAMA_MODEL",
        "OLLAMA_MODEL_DEV",
        "OLLAMA_MODEL_SCI",
        "OLLAMA_MODEL_PM",
        "OLLAMA_MODEL_ESCALATION",
    ]
    optional = [
        "OLLAMA_MODEL_PROMPT_OPTIMIZER",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "GOOGLE_API_KEY",
        "GEMINI_MODEL",
        "TONECLAW_ROOT",
    ]
    defaults = {
        "OLLAMA_BASE_URL": "http://localhost:11434",
        "OLLAMA_MODEL": "gemma4:e4b",
        "OLLAMA_MODEL_DEV": "fredrezones55/qwen3.5-opus:4b",
        "OLLAMA_MODEL_SCI": "gemma4:e4b",
        "OLLAMA_MODEL_PM": "gemma4:e4b",
        "OLLAMA_MODEL_ESCALATION": "gemma4:e4b",
        "OLLAMA_MODEL_PROMPT_OPTIMIZER": "gemma3:1b",
        "OPENROUTER_MODEL": "qwen/qwen3.6-plus:free",
        "GEMINI_MODEL": "gemini-2.5-flash",
    }

    effective: dict[str, str] = {}
    missing_required: list[str] = []
    for key in required:
        val = env.get(key, defaults.get(key, ""))
        if val:
            effective[key] = val
        else:
            missing_required.append(key)

    optional_present = [k for k in optional if env.get(k)]
    optional_missing = [k for k in optional if not env.get(k)]

    if missing_required:
        return CheckResult(
            name="env",
            status="error",
            message="missing required environment values",
            details={
                "missing_required": missing_required,
                "effective": effective,
                "optional_present": optional_present,
                "optional_missing": optional_missing,
            },
        )

    # At least one cloud key keeps MAX mode available.
    cloud_keys_present = [k for k in ("OPENROUTER_API_KEY", "GOOGLE_API_KEY") if k in optional_present]
    status = "ok" if cloud_keys_present else "warn"
    if status == "ok":
        message = f"environment looks good; cloud providers ready: {', '.join(cloud_keys_present)}"
    else:
        message = "environment usable; add OPENROUTER_API_KEY or GOOGLE_API_KEY to enable MAX mode"
    return CheckResult(
        name="env",
        status=status,
        message=message,
        details={
            "effective": effective,
            "optional_present": optional_present,
            "optional_missing": optional_missing,
        },
    )


def check_ollama() -> CheckResult:
    env = _effective_env()
    base_url = env.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")

    ollama_path = shutil.which("ollama")
    if not ollama_path:
        return CheckResult(
            name="ollama",
            status="error",
            message="ollama command not found in PATH",
            details={"base_url": base_url, "install_hint": "https://ollama.com/download"},
        )

    version_code, version_out, version_err = _run(["ollama", "--version"])
    version_ok = version_code == 0

    api_ok = False
    api_error = ""
    try:
        with urllib.request.urlopen(f"{base_url}/api/version", timeout=3) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            api_ok = resp.status == 200 and bool(body.strip())
    except urllib.error.URLError as exc:
        api_error = str(exc)
    except OSError as exc:
        api_error = str(exc)

    if not version_ok:
        return CheckResult(
            name="ollama",
            status="error",
            message="ollama command exists but failed to run",
            details={
                "path": ollama_path,
                "stdout": version_out,
                "stderr": version_err,
                "base_url": base_url,
                "api_ok": api_ok,
                "api_error": api_error,
            },
        )

    if not api_ok:
        return CheckResult(
            name="ollama",
            status="warn",
            message="ollama installed, but API is not reachable",
            details={
                "path": ollama_path,
                "version": version_out,
                "base_url": base_url,
                "api_ok": api_ok,
                "api_error": api_error,
            },
        )

    return CheckResult(
        name="ollama",
        status="ok",
        message="ollama command and API are healthy",
        details={
            "path": ollama_path,
            "version": version_out,
            "base_url": base_url,
            "api_ok": api_ok,
        },
    )


def _expected_models(env: dict[str, str]) -> list[str]:
    default = env.get("OLLAMA_MODEL", "gemma4:e4b")
    models = [
        env.get("OLLAMA_MODEL", default),
        env.get("OLLAMA_MODEL_DEV", default),
        env.get("OLLAMA_MODEL_SCI", default),
        env.get("OLLAMA_MODEL_PM", default),
        env.get("OLLAMA_MODEL_ESCALATION", "gemma4:e4b"),
    ]
    optimizer_model = env.get("OLLAMA_MODEL_PROMPT_OPTIMIZER", "").strip()
    if optimizer_model:
        models.append(optimizer_model)
    # Keep order stable while removing duplicates.
    seen: set[str] = set()
    unique: list[str] = []
    for m in models:
        if m and m not in seen:
            seen.add(m)
            unique.append(m)
    return unique


def _installed_models() -> tuple[set[str], str]:
    code, out, err = _run(["ollama", "list"])
    if code != 0:
        return set(), err or out

    installed: set[str] = set()
    for line in out.splitlines():
        text = line.strip()
        if not text or text.lower().startswith("name"):
            continue
        installed.add(text.split()[0])
    return installed, ""


def check_models(apply_fix: bool) -> CheckResult:
    env = _effective_env()
    expected = _expected_models(env)
    if not shutil.which("ollama"):
        return CheckResult(
            name="models",
            status="warn",
            message="cannot verify models because ollama is not installed",
            details={"expected": expected, "missing": expected, "pull_suggestions": []},
        )

    installed, err = _installed_models()
    if err and not installed:
        return CheckResult(
            name="models",
            status="warn",
            message="unable to list local ollama models",
            details={"expected": expected, "error": err, "missing": expected, "pull_suggestions": []},
        )

    missing = [m for m in expected if m not in installed]
    suggestions = [f"ollama pull {m}" for m in missing]
    status = "ok" if not missing else "warn"
    message = "all required models are available" if not missing else "some models are missing locally"

    return CheckResult(
        name="models",
        status=status,
        message=message,
        details={
            "expected": expected,
            "installed_count": len(installed),
            "missing": missing,
            "pull_suggestions": suggestions if apply_fix else suggestions,
        },
        fix_applied=False,
    )


def _expected_bins() -> tuple[list[str], str]:
    platform_suffix = "-x86_64-pc-windows-msvc.exe"
    if not TAURI_CONF.is_file():
        # Keep a fallback list if config is unavailable.
        return [
            "picoclaw" + platform_suffix,
            "himalaya" + platform_suffix,
            "vja" + platform_suffix,
            "gogcli" + platform_suffix,
            "minirag" + platform_suffix,
            "dpdispatcher" + platform_suffix,
        ], platform_suffix

    data = json.loads(TAURI_CONF.read_text(encoding="utf-8"))
    external = data.get("bundle", {}).get("externalBin", [])
    names = [pathlib.Path(item).name for item in external]
    return [f"{name}{platform_suffix}" for name in names], platform_suffix


def check_bins() -> CheckResult:
    expected, suffix = _expected_bins()
    present = {p.name for p in BINARIES_DIR.glob("*")} if BINARIES_DIR.exists() else set()
    missing = [name for name in expected if name not in present]
    unexpected = sorted([name for name in present if name.endswith(suffix) and name not in expected])

    if missing:
        return CheckResult(
            name="bins",
            status="error",
            message="missing expected sidecar binaries",
            details={
                "dir": str(BINARIES_DIR),
                "expected": expected,
                "missing": missing,
                "unexpected": unexpected,
            },
        )

    return CheckResult(
        name="bins",
        status="ok",
        message="all expected sidecar binaries are present",
        details={
            "dir": str(BINARIES_DIR),
            "expected": expected,
            "missing": [],
            "unexpected": unexpected,
        },
    )


def run_doctor(apply_fix: bool) -> dict[str, Any]:
    checks = [
        check_dirs(apply_fix),
        check_env(),
        check_ollama(),
        check_models(apply_fix),
        check_bins(),
    ]

    overall = "ok"
    if any(c.status == "error" for c in checks):
        overall = "error"
    elif any(c.status == "warn" for c in checks):
        overall = "warn"

    model_check = next((c for c in checks if c.name == "models"), None)
    suggestions = model_check.details.get("pull_suggestions", []) if model_check else []

    return {
        "mode": "fix" if apply_fix else "check",
        "project_root": str(ROOT),
        "overall_status": overall,
        "checks": [c.to_dict() for c in checks],
        "next_steps": suggestions,
    }


def print_human(report: dict[str, Any]) -> None:
    print(f"ToneClaw doctor ({report['mode']})")
    print(f"overall: {report['overall_status']}")
    for c in report["checks"]:
        print(f"- [{c['status']}] {c['name']}: {c['message']}")
        if c.get("fix_applied"):
            print("  fix: applied")

    steps = report.get("next_steps", [])
    if steps:
        print("suggested commands:")
        for s in steps:
            print(f"  {s}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Diagnose and fix ToneClaw local setup.")
    parser.add_argument("--check", action="store_true", help="run diagnostics only")
    parser.add_argument("--fix", action="store_true", help="apply safe local fixes")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_fix = args.fix and not args.check
    report = run_doctor(apply_fix=run_fix)

    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print_human(report)

    if report["overall_status"] == "error":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
