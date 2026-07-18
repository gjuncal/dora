from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from collections.abc import Callable

from .contracts import DoraJob, DoraNode, DoraResult
from .gateway import DoraGateway
from .picoclaw_adapter import run_picoclaw_job
from .router import route_job


def default_worker_node() -> DoraNode:
    return DoraNode(
        node_id="desktop-worker",
        role="worker",
        capabilities=["local_llm", "gpu", "heavy_rag", "documents", "code_tasks"],
        status="online",
        label="Desktop Worker",
    )


def run_worker_job(job: DoraJob, *, timeout: int = 300) -> DoraResult:
    return run_picoclaw_job(job, timeout=timeout)


def _now_ms() -> int:
    return int(time.time() * 1000)


def build_worker_http_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    token: str | None = None,
    node: DoraNode | None = None,
    runner: Callable[[DoraJob, int], DoraResult] | None = None,
) -> ThreadingHTTPServer:
    node = node or default_worker_node()
    worker_token = token if token is not None else os.environ.get("DORA_WORKER_TOKEN", "")
    job_runner = runner or (lambda job, timeout: run_worker_job(job, timeout=timeout))

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path.rstrip("/") == "/status":
                node.last_heartbeat = _now_ms()
                self._send_json(200, {"ok": True, "node": node.to_dict(), "auth": {"enabled": bool(worker_token)}})
                return
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.rstrip("/") != "/run":
                self._send_json(404, {"ok": False, "error": "not found"})
                return
            if worker_token:
                expected = f"Bearer {worker_token}"
                if self.headers.get("Authorization", "") != expected:
                    self._send_json(401, {"ok": False, "error": "unauthorized"})
                    return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                raw = json.loads(self.rfile.read(length).decode("utf-8"))
                job = DoraJob.from_dict(raw.get("job") if isinstance(raw.get("job"), dict) else raw)
                timeout = int(raw.get("timeout") or 300)
                node.status = "busy"
                node.last_heartbeat = _now_ms()
                result = job_runner(job, timeout)
                node.status = "online"
                node.last_heartbeat = _now_ms()
                self._send_json(200, {"ok": True, "node": node.to_dict(), "result": result.to_dict()})
            except Exception as exc:
                node.status = "online"
                node.last_heartbeat = _now_ms()
                self._send_json(500, {"ok": False, "node": node.to_dict(), "error": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)


def serve_worker(host: str = "127.0.0.1", port: int = 8765, *, token: str | None = None) -> None:
    build_worker_http_server(host=host, port=port, token=token).serve_forever()


class DoraWorker:
    def __init__(self, gateway: DoraGateway, node: DoraNode | None = None) -> None:
        self.gateway = gateway
        self.node = node or default_worker_node()
        self.gateway.register_node(self.node)

    def work_once(self, *, timeout: int = 300) -> dict:
        job = self.gateway.store.next_queued_job_for_target("worker")
        if job is None:
            for candidate in self.gateway.store.list_jobs(status="queued", limit=50):
                maybe_job = DoraJob.from_dict(candidate)
                decision = route_job(maybe_job, nodes=self.gateway.known_nodes(), cloud_available=self.gateway.config.cloud_available)
                self.gateway.store.save_router_decision(decision)
                if decision.target == "worker" and not decision.required_approvals:
                    job = maybe_job
                    break
        if job is None:
            return {"ok": True, "processed": False, "reason": "no worker jobs queued"}

        decision = route_job(job, nodes=self.gateway.known_nodes(), cloud_available=self.gateway.config.cloud_available)
        self.gateway.store.save_router_decision(decision)
        if decision.required_approvals:
            approvals = self.gateway._ensure_pending_approvals(job, decision.required_approvals)
            if approvals:
                return {"ok": True, "processed": True, "job": job.to_dict(), "decision": decision.to_dict(), "approvals": approvals}
        if decision.target != "worker":
            return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "next job is not routed to worker"}

        claimed_job = self.gateway.store.claim_job(job.id, "running")
        if claimed_job is None:
            return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "job was already claimed"}
        job = claimed_job
        self.node.status = "busy"
        self.gateway.register_node(self.node)
        try:
            result = run_worker_job(job, timeout=timeout)
            return {"ok": True, "processed": True, "decision": decision.to_dict(), **self.gateway._finish_job(job, result)}
        finally:
            self.node.status = "online"
            self.gateway.register_node(self.node)
