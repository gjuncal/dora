from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Iterable

from .contracts import DoraEvent, DoraJob, DoraResult


def build_picoclaw_chat_args(job: DoraJob, *, stream: bool = True) -> list[str]:
    args = ["chat", "--message", job.input, "--role", job.role]
    if stream:
        args.append("--stream")
    if job.metadata.get("session_id"):
        args.extend(["--session-id", str(job.metadata["session_id"])])
    if job.metadata.get("max_mode"):
        args.append("--max")
        provider = str(job.metadata.get("max_provider") or "")
        if provider and provider != "auto":
            args.extend(["--max-provider", provider])
    model_profile = str(job.metadata.get("model_profile") or "")
    if model_profile:
        args.extend(["--model-profile", model_profile])
    if job.metadata.get("no_history"):
        args.append("--no-history")
    return args


def picoclaw_event_to_dora_event(raw: dict, *, job_id: str) -> DoraEvent:
    return DoraEvent.from_picoclaw(raw, job_id=job_id)


def parse_picoclaw_ndjson(lines: Iterable[str], *, job_id: str) -> list[DoraEvent]:
    events: list[DoraEvent] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            raw = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(raw, dict):
            events.append(picoclaw_event_to_dora_event(raw, job_id=job_id))
    return events


def run_picoclaw_job(job: DoraJob, *, cwd: str | Path | None = None, timeout: int = 300) -> DoraResult:
    root = Path(cwd) if cwd is not None else Path(__file__).resolve().parents[2]
    command = [sys.executable, str(root / "scripts" / "picoclaw.py"), *build_picoclaw_chat_args(job)]
    try:
        completed = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except Exception as exc:
        return DoraResult(job_id=job.id, success=False, error=str(exc))

    events = parse_picoclaw_ndjson(completed.stdout.splitlines(), job_id=job.id)
    response = ""
    provider = ""
    model = ""
    for event in events:
        payload = event.payload
        if payload.get("type") == "final" and isinstance(payload.get("response"), str):
            response += payload["response"]
            provider = str(payload.get("provider") or provider)
            model = str(payload.get("model") or model)
        elif not payload.get("type") and isinstance(payload.get("response"), str):
            response += payload["response"]
            provider = str(payload.get("provider") or provider)
            model = str(payload.get("model") or model)

    return DoraResult(
        job_id=job.id,
        success=completed.returncode == 0,
        response=response,
        events=[event.to_dict() for event in events],
        error=completed.stderr.strip() if completed.returncode else "",
        provider=provider,
        model=model,
    )
