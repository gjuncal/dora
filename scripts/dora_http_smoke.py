from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import uuid
from pathlib import Path

from dora_core.contracts import DoraEvent, DoraJob, DoraNode, DoraResult
from dora_core.gateway import DoraGateway, GatewayConfig
from dora_core.worker import build_worker_http_server

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


def run_smoke(db_path: str, *, token: str, host: str = "127.0.0.1") -> dict:
    def fake_runner(job: DoraJob, timeout: int) -> DoraResult:
        event = DoraEvent.from_picoclaw(
            {"type": "final", "response": "worker smoke ok", "provider": "dora-smoke", "model": "fake"},
            job_id=job.id,
        )
        return DoraResult(
            job_id=job.id,
            success=True,
            response="worker smoke ok",
            events=[event.to_dict()],
            provider="dora-smoke",
            model="fake",
        )

    server = build_worker_http_server(host=host, port=0, token=token, runner=fake_runner)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        gateway = DoraGateway(GatewayConfig(store_path=db_path, worker_token=token, local_execution=False))
        worker_url = f"http://{host}:{port}"
        gateway.register_node(
            DoraNode(
                node_id="desktop-worker-smoke",
                role="worker",
                capabilities=["heavy_rag", "gpu"],
                status="online",
                label="Desktop Worker Smoke",
                metadata={"worker_url": worker_url},
            )
        )
        job = DoraJob(
            input=f"rode RAG pesado com GPU smoke {uuid.uuid4().hex[:8]}",
            source="desktop",
            required_capabilities=["heavy_rag"],
        )
        enqueued = gateway.enqueue_job(job)
        processed = gateway.process_next_job()
        stored = gateway.store.get_job(job.id)
        events = gateway.store.list_events(job.id)
        status = gateway.runtime_status()

        ok = (
            stored is not None
            and stored.status == "completed"
            and processed.get("processed") is True
            and processed.get("result", {}).get("response") == "worker smoke ok"
            and bool(events)
        )
        return {
            "ok": ok,
            "db": db_path,
            "worker_url": worker_url,
            "job_id": job.id,
            "enqueued": enqueued,
            "processed": processed,
            "stored_job": stored.to_dict() if stored else None,
            "events": events,
            "runtime_status": status,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main() -> int:
    parser = argparse.ArgumentParser(prog="dora-http-smoke")
    parser.add_argument("--db", default="")
    parser.add_argument("--token", default="dora-smoke-token")
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    db_path = args.db
    if not db_path:
        db_path = str(Path(tempfile.gettempdir()) / f"dora_http_smoke_{uuid.uuid4().hex}.db")

    result = run_smoke(db_path, token=args.token, host=args.host)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
