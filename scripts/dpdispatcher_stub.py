"""
dpdispatcher_stub.py - Local DPDispatcher-compatible simulator for ToneClaw.

Implements submit/status/cancel with persisted job state so the UI and tools can
exercise a real lifecycle even without a remote HPC cluster.
"""
import sys
import json
import os
import time
from pathlib import Path

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


VERSION = "0.2.0"


def _project_root() -> Path:
    env = os.environ.get("TONECLAW_ROOT")
    if env:
        p = Path(env)
        if p.exists():
            return p
    return Path(__file__).resolve().parents[1]


PROJECT_ROOT = _project_root()
STATE_DIR = PROJECT_ROOT / "agent" / "dpdispatcher_v1"
JOBS_FILE = STATE_DIR / "jobs.json"


def _ensure() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not JOBS_FILE.exists():
        JOBS_FILE.write_text(json.dumps({"jobs": []}, indent=2), encoding="utf-8")


def _load_jobs() -> list[dict]:
    _ensure()
    try:
        payload = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("jobs"), list):
            return payload["jobs"]
    except Exception:
        pass
    return []


def _save_jobs(jobs: list[dict]) -> None:
    _ensure()
    JOBS_FILE.write_text(json.dumps({"jobs": jobs}, indent=2, ensure_ascii=False), encoding="utf-8")


def _refresh_job(job: dict, now: float) -> dict:
    status = str(job.get("status", "queued"))
    if status in ("completed", "failed", "canceled"):
        return job

    submitted = float(job.get("submitted_at", now))
    elapsed = max(0.0, now - submitted)

    # Deterministic local lifecycle: queued -> running -> completed
    if elapsed < 2:
        job["status"] = "queued"
        job["progress"] = 0
    elif elapsed < 8:
        job["status"] = "running"
        job["progress"] = int(((elapsed - 2) / 6.0) * 100)
        if not job.get("started_at"):
            job["started_at"] = submitted + 2
    else:
        job["status"] = "completed"
        job["progress"] = 100
        if not job.get("started_at"):
            job["started_at"] = submitted + 2
        if not job.get("completed_at"):
            job["completed_at"] = submitted + 8

    return job


def _refresh_all(jobs: list[dict]) -> list[dict]:
    now = time.time()
    return [_refresh_job(j, now) for j in jobs]


def submit(config_path: str, name: str | None = None, scheduler: str = "slurm") -> dict:
    jobs = _load_jobs()
    jobs = _refresh_all(jobs)

    now = time.time()
    job_id = f"job_{int(now * 1000)}"
    config = Path(config_path)

    job = {
        "job_id": job_id,
        "id": job_id,
        "name": name or config.stem or "DPDispatcher Job",
        "config_path": str(config),
        "batch_type": scheduler,
        "scheduler": scheduler,
        "status": "queued",
        "submitted_at": now,
        "progress": 0,
    }
    jobs.append(job)
    _save_jobs(jobs)
    return {"job_id": job_id, "status": "queued", "scheduler": scheduler}


def status(job_id: str | None = None) -> list[dict] | dict:
    jobs = _load_jobs()
    jobs = _refresh_all(jobs)
    _save_jobs(jobs)

    if job_id:
        for j in jobs:
            if j.get("job_id") == job_id or j.get("id") == job_id:
                return j
        return {"error": f"Job not found: {job_id}"}

    jobs.sort(key=lambda j: float(j.get("submitted_at", 0)), reverse=True)
    return jobs


def cancel(job_id: str) -> dict:
    jobs = _load_jobs()
    jobs = _refresh_all(jobs)
    found = None
    for j in jobs:
        if j.get("job_id") == job_id or j.get("id") == job_id:
            found = j
            break

    if not found:
        return {"error": f"Job not found: {job_id}"}

    if found.get("status") in ("completed", "failed"):
        return {"job_id": job_id, "status": found.get("status"), "canceled": False}

    found["status"] = "canceled"
    found["progress"] = int(found.get("progress", 0))
    found["canceled_at"] = time.time()
    _save_jobs(jobs)
    return {"job_id": job_id, "status": "canceled", "canceled": True}


def _get_arg(args: list[str], flag: str, default=None):
    if flag in args:
        idx = args.index(flag) + 1
        if idx < len(args):
            return args[idx]
    return default


def main() -> None:
    args = sys.argv[1:]

    if not args or args[0] in ("--version", "-V"):
        print(f"dpdispatcher {VERSION} (ToneClaw local simulator)")
        sys.exit(0)

    cmd = args[0]

    if cmd == "list":
        print(json.dumps({"jobs": status()}, ensure_ascii=False))
        sys.exit(0)

    if cmd == "submission":
        sub = args[1] if len(args) > 1 else ""

        if sub == "status":
            job_id = _get_arg(args, "--job-id")
            print(json.dumps(status(job_id), ensure_ascii=False))
            sys.exit(0)

        if sub == "submit":
            if len(args) < 3:
                print(json.dumps({"error": "Missing config path"}))
                sys.exit(1)
            config_path = args[2]
            name = _get_arg(args, "--name")
            scheduler = _get_arg(args, "--scheduler", "slurm")
            print(json.dumps(submit(config_path, name=name, scheduler=scheduler), ensure_ascii=False))
            sys.exit(0)

        if sub == "cancel":
            if len(args) < 3:
                print(json.dumps({"error": "Missing job id"}))
                sys.exit(1)
            job_id = args[2]
            print(json.dumps(cancel(job_id), ensure_ascii=False))
            sys.exit(0)

    print(json.dumps({"error": f"Unknown command: {cmd}"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
