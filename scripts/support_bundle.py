from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
import zipfile
from pathlib import Path

from picoclaw_core.finetune.datasets import redact_pii

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "agent"

SECRET_PATTERNS = [
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "authorization",
    "openrouter",
    "google_api",
    "anthropic",
]


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return path.name


def _redact_text(text: str) -> str:
    redacted = redact_pii(text)
    lines = []
    for line in redacted.splitlines():
        lowered = line.lower()
        if any(key in lowered for key in SECRET_PATTERNS) and (":" in line or "=" in line):
            if ":" in line:
                key = line.split(":", 1)[0]
                lines.append(f"{key}: <REDACTED>")
            else:
                key = line.split("=", 1)[0]
                lines.append(f"{key}=<REDACTED>")
        else:
            lines.append(line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def _write_text(output_root: Path, relative: str, text: str) -> None:
    target = output_root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _copy_redacted(output_root: Path, source: Path, relative: str | None = None, max_bytes: int = 256_000) -> bool:
    if not source.exists() or not source.is_file():
        return False
    try:
        text = source.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return False
    if len(text.encode("utf-8", errors="replace")) > max_bytes:
        text = text[-max_bytes:]
        text = f"... [truncated to last {max_bytes} bytes]\n{text}"
    _write_text(output_root, relative or _rel(source), _redact_text(text))
    return True


def _copy_configs(output_root: Path) -> list[str]:
    copied: list[str] = []
    if not AGENT_DIR.exists():
        return copied
    for pattern in ("*.yaml", "*.yml", "*.json", "prompts/*.md", "skills/**/*.md"):
        for source in AGENT_DIR.glob(pattern):
            if "_drafts" in source.parts:
                pass
            if source.is_file() and _copy_redacted(output_root, source):
                copied.append(_rel(source))
    return copied


def _copy_docs(output_root: Path) -> list[str]:
    copied: list[str] = []
    for relative in [
        "docs/EVAL_BASELINE.md",
        "docs/EVAL_BASELINE_CLOUD.md",
        "docs/ACABAMENTO_STATUS_MATRIX.md",
        "docs/BUGS_CONHECIDOS_ACABAMENTO.md",
        "docs/QA_SMOKE_E2E.md",
        "docs/TESTING.md",
    ]:
        source = ROOT / relative
        if _copy_redacted(output_root, source, relative):
            copied.append(relative)
    return copied


def _copy_telemetry(output_root: Path, tail_lines: int) -> list[str]:
    copied: list[str] = []
    telemetry_dir = AGENT_DIR / "telemetry_v1"
    for name in ("telemetry_events.jsonl", "provider_attempts.jsonl"):
        source = telemetry_dir / name
        if not source.exists():
            continue
        try:
            lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        text = "\n".join(lines[-tail_lines:]) + ("\n" if lines else "")
        relative = f"agent/telemetry_v1/{name}"
        _write_text(output_root, relative, _redact_text(text))
        copied.append(relative)
    return copied


def _copy_logs(output_root: Path, tail_lines: int) -> list[str]:
    copied: list[str] = []
    for source in sorted(ROOT.glob("*.log")) + sorted(ROOT.glob("*.err.log")):
        try:
            lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        text = "\n".join(lines[-tail_lines:]) + ("\n" if lines else "")
        relative = f"logs/{source.name}"
        _write_text(output_root, relative, _redact_text(text))
        copied.append(relative)
    return copied


def _dataset_manifest() -> list[dict]:
    datasets_dir = AGENT_DIR / "datasets"
    if not datasets_dir.exists():
        return []
    rows: list[dict] = []
    for source in sorted(datasets_dir.glob("*.jsonl")):
        try:
            entries = sum(1 for line in source.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip())
            size_bytes = source.stat().st_size
            modified = source.stat().st_mtime
        except Exception:
            continue
        rows.append(
            {
                "path": _rel(source),
                "entries": entries,
                "size_bytes": size_bytes,
                "modified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(modified)),
                "included": False,
            }
        )
    return rows


def _versions() -> dict:
    package_json = ROOT / "package.json"
    package = {}
    if package_json.exists():
        try:
            package = json.loads(package_json.read_text(encoding="utf-8"))
        except Exception:
            package = {}
    return {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "package_name": package.get("name", ""),
        "package_version": package.get("version", ""),
    }


def _make_zip(folder: Path) -> Path:
    zip_path = folder.with_suffix(".zip")
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for source in folder.rglob("*"):
            if source.is_file():
                archive.write(source, source.relative_to(folder))
    return zip_path


def generate_support_bundle(output: str | Path, *, zip_output: bool = False, tail_lines: int = 200) -> dict:
    output_root = Path(output)
    if output_root.exists() and output_root.is_file():
        raise ValueError(f"Output path is a file: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)

    copied_configs = _copy_configs(output_root)
    copied_docs = _copy_docs(output_root)
    copied_telemetry = _copy_telemetry(output_root, tail_lines)
    copied_logs = _copy_logs(output_root, tail_lines)
    dataset_manifest = _dataset_manifest()

    manifest = {
        "bundle_version": "support_bundle_v1",
        "versions": _versions(),
        "redaction": {
            "enabled": True,
            "datasets_included": False,
            "note": "Configs, logs and telemetry are best-effort redacted. Full datasets are not copied by default.",
        },
        "files": {
            "configs": copied_configs,
            "docs": copied_docs,
            "telemetry": copied_telemetry,
            "logs": copied_logs,
        },
        "datasets": dataset_manifest,
    }
    _write_text(output_root, "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    zip_path = ""
    if zip_output:
        zip_path = str(_make_zip(output_root))

    return {
        "created": True,
        "path": str(output_root),
        "zip_path": zip_path,
        "files": sum(len(v) for v in manifest["files"].values()) + 1,
        "datasets_listed": len(dataset_manifest),
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="support_bundle")
    parser.add_argument("--output", default=str(ROOT / "tmp" / "support-bundle"))
    parser.add_argument("--zip", action="store_true")
    parser.add_argument("--tail-lines", type=int, default=200)
    args = parser.parse_args()
    result = generate_support_bundle(args.output, zip_output=args.zip, tail_lines=max(1, args.tail_lines))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
