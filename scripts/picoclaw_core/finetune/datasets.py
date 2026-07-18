from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


PII_PATTERNS = [
    (r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", "<EMAIL>"),
    (r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<IP>"),
    (r"(?i)(api[_\-]?key|access[_\-]?token|auth[_\-]?token|bearer|token|secret|password)\s*[:=]\s*\S+", r"\1=<REDACTED>"),
    (r"(?i)\bauthorization\s*:\s*bearer\s+[A-Za-z0-9._\-]+", "authorization=<REDACTED>"),
    (r"\b(?:sk|pk|rk|ghp|gho|github_pat)_[A-Za-z0-9_]{16,}\b", "<TOKEN>"),
    (r"\bsk-[A-Za-z0-9_\-]{16,}\b", "<TOKEN>"),
    (r"(?<![\w])\+?(?:[\s().-]*\d){10,}(?![\w])", "<PHONE>"),
    (r"[A-Za-z]:\\[^\s\"'<>|*?]+", "<PATH>"),
    (r"/(?:home|Users|root)/[^\s\"']+", "<PATH>"),
]


def redact_pii(text: str) -> str:
    redacted = str(text or "")
    for pattern, replacement in PII_PATTERNS:
        redacted = re.sub(pattern, replacement, redacted)
    return redacted


def _tools_used(entry: dict[str, Any]) -> list[str]:
    tools = entry.get("tool_calls", [])
    if not isinstance(tools, list):
        return []
    names = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        name = str(tool.get("tool") or tool.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    return names


def _has_blocked_tool(entry: dict[str, Any]) -> bool:
    for tool in entry.get("tool_calls", []) if isinstance(entry.get("tool_calls"), list) else []:
        if not isinstance(tool, dict):
            continue
        result = tool.get("result", "")
        if isinstance(result, dict) and result.get("error"):
            return True
        text = json.dumps(result, ensure_ascii=False).lower() if isinstance(result, (dict, list)) else str(result).lower()
        if "blocked" in text or "tool_blocked" in text:
            return True
    return False


def is_positive_example(entry: dict[str, Any], *, require_approved: bool = False) -> bool:
    if require_approved and not entry.get("approved"):
        return False
    if entry.get("error") or entry.get("success") is False:
        return False
    if _has_blocked_tool(entry):
        return False
    user = str(entry.get("user") or "").strip()
    assistant = str(entry.get("assistant") or "").strip()
    return bool(user and assistant)


def approved_dataset_rows(
    entries: list[dict[str, Any]],
    *,
    role: str | None = None,
    redact: bool = True,
    require_approved: bool = False,
    max_samples: int = 0,
    dedupe: bool = True,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    for entry in entries:
        if role and entry.get("role") != role:
            continue
        if not is_positive_example(entry, require_approved=require_approved):
            continue

        user = str(entry.get("user") or "")
        assistant = str(entry.get("assistant") or "")
        fingerprint = hashlib.sha256(f"{user}\n{assistant}".encode("utf-8")).hexdigest()
        if dedupe and fingerprint in seen:
            continue
        seen.add(fingerprint)

        if redact:
            user = redact_pii(user)
            assistant = redact_pii(assistant)

        rows.append(
            {
                "role": str(entry.get("role") or role or ""),
                "user": user,
                "assistant": assistant,
                "tools_used": _tools_used(entry),
                "model_profile": str(entry.get("model_profile") or entry.get("model") or ""),
                "quality_label": str(entry.get("quality_label") or "approved"),
            }
        )
        if max_samples and len(rows) >= max_samples:
            break

    return rows


def write_jsonl(rows: list[dict[str, Any]], output_path: str | Path) -> dict[str, Any]:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"generated": True, "path": str(path), "entries": len(rows), "size_bytes": path.stat().st_size}
