from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .contracts import DoraApproval, DoraEvent, DoraJob, DoraNode, DoraResult
from .orchestrator import approve_task_step, cancel_task, create_task, plan_task, run_task
from .picoclaw_adapter import run_picoclaw_job
from .router import route_job
from .store import DoraStore

# WP-15: remote (Telegram) tasks always run under the "research" permission profile
# (read + network only, no shell/writes/admin) -- never the caller's choice, so a
# compromised or misconfigured chat can't escalate to a destructive profile remotely.
REMOTE_TASK_ROLE = "developer"
REMOTE_TASK_PERMISSION_PROFILE = "research"


def _now_ms() -> int:
    import time

    return int(time.time() * 1000)


@dataclass
class GatewayConfig:
    store_path: str = "agent/dora_gateway.db"
    telegram_token: str = ""
    allowed_chat_ids: list[str] | None = None
    worker_token: str = ""
    cloud_provider: str = "cloud"
    cloud_available: bool = False
    local_execution: bool = True
    max_retries: int = 2
    node_stale_ms: int = 120_000
    telegram_rate_limit_per_minute: int = 20

    @classmethod
    def from_env(cls) -> "GatewayConfig":
        allowed_raw = os.environ.get("DORA_TELEGRAM_ALLOWED_CHATS", "")
        allowed = [item.strip() for item in allowed_raw.split(",") if item.strip()]
        return cls(
            store_path=os.environ.get("DORA_GATEWAY_DB", "agent/dora_gateway.db"),
            telegram_token=os.environ.get("DORA_TELEGRAM_BOT_TOKEN", ""),
            allowed_chat_ids=allowed,
            worker_token=os.environ.get("DORA_GATEWAY_WORKER_TOKEN") or os.environ.get("DORA_WORKER_TOKEN", ""),
            cloud_provider=os.environ.get("DORA_CLOUD_PROVIDER", "cloud"),
            cloud_available=os.environ.get("DORA_CLOUD_AVAILABLE", "").lower() in {"1", "true", "yes"},
            local_execution=os.environ.get("DORA_GATEWAY_LOCAL_EXECUTION", "1").lower() not in {"0", "false", "no"},
            max_retries=int(os.environ.get("DORA_GATEWAY_MAX_RETRIES", "2") or "2"),
            node_stale_ms=int(os.environ.get("DORA_NODE_STALE_MS", "120000") or "120000"),
            telegram_rate_limit_per_minute=int(os.environ.get("DORA_TELEGRAM_RATE_LIMIT_PER_MINUTE", "20") or "20"),
        )


def _node_by_id(nodes: list[DoraNode], node_id: str) -> DoraNode | None:
    for node in nodes:
        if node.node_id == node_id:
            return node
    return None


class DoraGateway:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.store = DoraStore(config.store_path)
        self.register_node(self.gateway_node())

    def gateway_node(self) -> DoraNode:
        return DoraNode(
            node_id="notebook-gateway",
            role="gateway",
            capabilities=["telegram", "documents", "email", "calendar", "tasks", "external_api", "light_rag"],
            status="online",
            label="Notebook Gateway",
        )

    def register_node(self, node: DoraNode) -> dict[str, Any]:
        self.store.save_node(node)
        return node.to_dict()

    def unregister_node(self, node_id: str) -> dict[str, Any]:
        if node_id == "notebook-gateway":
            return {"ok": False, "error": "cannot unregister the gateway node", "node_id": node_id}
        deleted = self.store.delete_node(node_id)
        return {"ok": deleted, "node_id": node_id, "error": "" if deleted else "node not found"}

    def known_nodes(self) -> list[DoraNode]:
        nodes = [DoraNode.from_dict(raw) for raw in self.store.list_nodes()]
        if not any(node.node_id == "notebook-gateway" for node in nodes):
            nodes.append(self.gateway_node())
        return nodes

    def refresh_worker_health(self, *, timeout: int = 2) -> list[DoraNode]:
        refreshed: list[DoraNode] = []
        now = _now_ms()
        for node in self.known_nodes():
            worker_url = str(node.metadata.get("worker_url") or "").rstrip("/")
            if node.role != "worker":
                refreshed.append(node)
                continue
            if not worker_url:
                if node.status in {"online", "busy"} and node.last_heartbeat and now - node.last_heartbeat > self.config.node_stale_ms:
                    node.status = "offline"
                    node.metadata["last_health_error"] = "heartbeat stale"
                    self.store.save_node(node)
                refreshed.append(node)
                continue
            try:
                with urllib.request.urlopen(f"{worker_url}/status", timeout=timeout) as response:
                    raw = json.loads(response.read().decode("utf-8"))
                raw_node = raw.get("node") if isinstance(raw, dict) else None
                if isinstance(raw_node, dict):
                    remote_node = DoraNode.from_dict(raw_node)
                    node.status = remote_node.status
                    node.last_heartbeat = remote_node.last_heartbeat or _now_ms()
                    node.capabilities = remote_node.capabilities or node.capabilities
                    node.label = remote_node.label or node.label
                else:
                    node.status = "online"
                    node.last_heartbeat = _now_ms()
                self.store.save_node(node)
            except Exception as exc:
                node.status = "offline"
                node.metadata["last_health_error"] = str(exc)
                self.store.save_node(node)
            refreshed.append(node)
        return refreshed

    def enqueue_job(self, job: DoraJob) -> dict[str, Any]:
        self.store.save_job(job)
        decision = route_job(
            job,
            nodes=self.known_nodes(),
            cloud_available=self.config.cloud_available or "external_api" in job.required_capabilities,
        )
        self.store.save_router_decision(decision)
        return {"job": job.to_dict(), "decision": decision.to_dict()}

    def list_jobs(self, *, status: str | None = None, limit: int = 50) -> dict[str, Any]:
        return {"ok": True, "jobs": self.store.list_jobs(status=status, limit=limit), "job_counts": self.store.count_jobs_by_status()}

    def job_detail(self, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if job is None:
            return {"ok": False, "error": "job not found", "job_id": job_id}
        return {
            "ok": True,
            "job": job.to_dict(),
            "events": self.store.list_events(job_id),
            "approvals": self.store.list_approvals(job_id=job_id, limit=100),
            "decision": self.store.latest_router_decision(),
        }

    def cancel_job(self, job_id: str, reason: str = "") -> dict[str, Any]:
        job = self.store.cancel_job(job_id, reason=reason)
        if job is None:
            return {"ok": False, "error": "job not found", "job_id": job_id}
        self.store.save_event(
            DoraEvent(job_id=job.id, type="job_canceled", source="gateway", payload={"reason": reason})
        )
        self._notify_job(job, f"Job cancelado: {job.id}" + (f"\nMotivo: {reason}" if reason else ""))
        return {"ok": True, "job": job.to_dict()}

    def retry_job(self, job_id: str) -> dict[str, Any]:
        job = self.store.retry_job(job_id)
        if job is None:
            return {"ok": False, "error": "job not found", "job_id": job_id}
        self.store.save_event(DoraEvent(job_id=job.id, type="job_retried", source="gateway", payload={}))
        return {"ok": True, "job": job.to_dict()}

    def runtime_status(self) -> dict[str, Any]:
        nodes = self.refresh_worker_health()
        return {
            "ok": True,
            "db": self.config.store_path,
            "telegram_configured": bool(self.config.telegram_token),
            "worker_auth_configured": bool(self.config.worker_token),
            "telegram_offset": self.store.get_state("telegram_offset"),
            "job_counts": self.store.count_jobs_by_status(),
            "max_retries": self.config.max_retries,
            "node_stale_ms": self.config.node_stale_ms,
            "nodes": [node.to_dict() for node in nodes],
            "queued_jobs": self.store.list_jobs(status="queued", limit=20),
            "awaiting_approval_jobs": self.store.list_jobs(status="awaiting_approval", limit=20),
            "pending_approvals": self.store.list_approvals(status="pending", limit=20),
            "last_decision": self.store.latest_router_decision(),
        }

    def telegram_get_updates(self, *, offset: int | None = None, timeout: int = 25) -> dict[str, Any]:
        if not self.config.telegram_token:
            return {"ok": False, "error": "DORA_TELEGRAM_BOT_TOKEN is not configured"}
        params = {"timeout": str(timeout)}
        if offset is not None:
            params["offset"] = str(offset)
        url = (
            f"https://api.telegram.org/bot{self.config.telegram_token}/getUpdates?"
            + urllib.parse.urlencode(params)
        )
        with urllib.request.urlopen(url, timeout=timeout + 5) as response:
            return json.loads(response.read().decode("utf-8"))

    def telegram_send_message(self, chat_id: str, text: str) -> dict[str, Any]:
        if not self.config.telegram_token:
            return {"ok": False, "error": "DORA_TELEGRAM_BOT_TOKEN is not configured"}
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
        url = f"https://api.telegram.org/bot{self.config.telegram_token}/sendMessage"
        with urllib.request.urlopen(url, data=data, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))

    def job_from_telegram_message(self, message: dict[str, Any]) -> DoraJob | None:
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        chat_id = str(chat.get("id") or "")
        if self.config.allowed_chat_ids and chat_id not in self.config.allowed_chat_ids:
            return None
        text = str(message.get("text") or "").strip()
        if not text:
            return None
        return DoraJob(
            source="telegram",
            intent="chat",
            role="developer",
            input=text,
            metadata={"telegram_chat_id": chat_id, "telegram_message_id": message.get("message_id")},
        )

    def handle_telegram_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        chat_id = str(chat.get("id") or "")
        if self.config.allowed_chat_ids and chat_id not in self.config.allowed_chat_ids:
            return None
        text = str(message.get("text") or "").strip()
        if not text:
            return None
        if not self._within_rate_limit(chat_id):
            self.telegram_send_message(chat_id, "Muitas mensagens em pouco tempo. Aguarde um minuto e tente novamente.")
            return {"type": "rate_limited", "chat_id": chat_id}
        parts = text.split()
        command = parts[0].lower()
        if command in {"/approve", "approve"} and len(parts) >= 2:
            task_result = self._resolve_task_approval(parts[1], True)
            if task_result is not None:
                return task_result
            approval = self.resolve_approval(parts[1], "approved", "approved from telegram")
            if approval is None:
                self.telegram_send_message(chat_id, f"Aprovacao nao encontrada: {parts[1]}")
                return {"type": "approval_missing", "approval_id": parts[1]}
            self.telegram_send_message(chat_id, f"Aprovado: {approval.id}. Job: {approval.job_id}")
            return {"type": "approval", "approval": approval.to_dict()}
        if command in {"/deny", "deny"} and len(parts) >= 2:
            task_result = self._resolve_task_approval(parts[1], False)
            if task_result is not None:
                return task_result
            approval = self.resolve_approval(parts[1], "denied", "denied from telegram")
            if approval is None:
                self.telegram_send_message(chat_id, f"Aprovacao nao encontrada: {parts[1]}")
                return {"type": "approval_missing", "approval_id": parts[1]}
            self.telegram_send_message(chat_id, f"Negado: {approval.id}. Job cancelado: {approval.job_id}")
            return {"type": "approval", "approval": approval.to_dict()}
        if command in {"/task", "task"}:
            if len(parts) < 2:
                self.telegram_send_message(chat_id, "Uso: /task <objetivo>")
                return {"type": "task_missing_goal"}
            goal = text.split(" ", 1)[1].strip()
            return {"type": "task", **self.create_remote_task(chat_id, goal)}
        if command in {"/cancel", "cancel"}:
            if len(parts) < 2:
                self.telegram_send_message(chat_id, "Uso: /cancel <id>")
                return {"type": "cancel_missing_id"}
            return self._handle_remote_cancel(chat_id, parts[1])
        if command in {"/status", "status"}:
            status = self.runtime_status()
            counts = status.get("job_counts") if isinstance(status.get("job_counts"), dict) else {}
            self.telegram_send_message(
                chat_id,
                "Dora Gateway online.\n"
                + f"Fila: {counts.get('queued', 0)}\n"
                + f"Rodando: {counts.get('running', 0)}\n"
                + f"Aprovacoes: {counts.get('awaiting_approval', 0)}\n"
                + f"Falhas: {counts.get('failed', 0)}",
            )
            return {"type": "status", "status": status}
        if command in {"/jobs", "jobs"}:
            status_filter = parts[1] if len(parts) >= 2 and not parts[1].startswith("/") else "queued"
            result = self.list_jobs(status=status_filter, limit=5)
            lines = [f"Jobs {status_filter}:"]
            for item in result["jobs"]:
                lines.append(f"{item.get('id')} {item.get('source')} {str(item.get('input') or '')[:80]}")
            if len(lines) == 1:
                lines.append("nenhum")
            self.telegram_send_message(chat_id, "\n".join(lines))
            return {"type": "jobs", **result}
        job = self.job_from_telegram_message(message)
        if job is None:
            return None
        return {"type": "job", **self.enqueue_job(job)}

    def poll_telegram_once(self, *, offset: int | None = None, timeout: int = 25) -> dict[str, Any]:
        effective_offset = offset
        if effective_offset is None:
            saved_offset = self.store.get_state("telegram_offset")
            effective_offset = int(saved_offset) if isinstance(saved_offset, int) else None
        updates = self.telegram_get_updates(offset=effective_offset, timeout=timeout)
        if not updates.get("ok"):
            return updates
        enqueued = []
        next_offset = effective_offset
        for item in updates.get("result", []):
            if isinstance(item, dict) and isinstance(item.get("update_id"), int):
                next_offset = int(item["update_id"]) + 1
            message = item.get("message") if isinstance(item, dict) else None
            if not isinstance(message, dict):
                continue
            handled = self.handle_telegram_message(message)
            if handled is not None:
                enqueued.append(handled)
        if isinstance(next_offset, int):
            self.store.set_state("telegram_offset", next_offset)
        return {"ok": True, "enqueued": enqueued, "next_offset": next_offset}

    def _within_rate_limit(self, chat_id: str) -> bool:
        limit = self.config.telegram_rate_limit_per_minute
        if limit <= 0:
            return True
        window_ms = 60_000
        now = _now_ms()
        key = f"telegram_rate_{chat_id}"
        recent = [t for t in (self.store.get_state(key) or []) if isinstance(t, (int, float)) and now - t < window_ms]
        if len(recent) >= limit:
            self.store.set_state(key, recent)
            return False
        recent.append(now)
        self.store.set_state(key, recent)
        return True

    def create_remote_task(self, chat_id: str, goal: str) -> dict[str, Any]:
        task = create_task(
            self.store,
            goal,
            project="remote",
            role=REMOTE_TASK_ROLE,
            permission_profile=REMOTE_TASK_PERMISSION_PROFILE,
        )
        task.metadata["telegram_chat_id"] = chat_id
        self.store.save_task(task)
        task = plan_task(self.store, task.id)
        if task.status == "failed":
            self._notify_task(task, f"Nao consegui planejar a tarefa {task.id}: {task.metadata.get('planning_error', 'erro desconhecido')}")
            return {"task": task.to_dict()}
        task = run_task(self.store, task.id)
        self._notify_task_status(task)
        return {"task": task.to_dict()}

    def _notify_task(self, task, text: str) -> None:
        chat_id = str(task.metadata.get("telegram_chat_id") or "")
        if chat_id:
            self.telegram_send_message(chat_id, text)

    def _notify_task_status(self, task) -> None:
        if task.status == "blocked":
            pending = [step for step in task.steps if step.status == "awaiting_approval"]
            lines = [f"Tarefa {task.id} aguardando aprovacao."]
            for step in pending:
                lines.append(f"- {step.description} (tool={step.tool}, args={json.dumps(step.tool_args, ensure_ascii=False)})")
                lines.append(f"  /approve {step.approval_id} ou /deny {step.approval_id}")
            self._notify_task(task, "\n".join(lines))
        elif task.status == "completed":
            self._notify_task(task, f"Tarefa {task.id} concluida.")
        elif task.status == "failed":
            error = next((step.error for step in reversed(task.steps) if step.error), task.metadata.get("planning_error", ""))
            self._notify_task(task, f"Tarefa {task.id} falhou: {error}")

    def _resolve_task_approval(self, approval_id: str, approved: bool) -> dict[str, Any] | None:
        stored_approval = self.store.get_approval(approval_id)
        if stored_approval is None:
            return None
        task = self.store.get_task(stored_approval.job_id)
        if task is None:
            return None
        reason = "approved from telegram" if approved else "denied from telegram"
        task = approve_task_step(self.store, task.id, approval_id, approved, reason)
        self._notify_task_status(task)
        return {"type": "task_approval", "task": task.to_dict()}

    def _handle_remote_cancel(self, chat_id: str, target_id: str) -> dict[str, Any]:
        task = self.store.get_task(target_id)
        if task is not None:
            task = cancel_task(self.store, target_id, "canceled from telegram")
            self.telegram_send_message(chat_id, f"Tarefa cancelada: {task.id}")
            return {"type": "task_canceled", "task": task.to_dict()}
        result = self.cancel_job(target_id, "canceled from telegram")
        if not result.get("ok"):
            self.telegram_send_message(chat_id, f"Nao encontrado para cancelar: {target_id}")
            return {"type": "cancel_missing", "id": target_id}
        return {"type": "job_canceled", **result}

    def _notify_job(self, job: DoraJob, text: str) -> dict[str, Any] | None:
        chat_id = str(job.metadata.get("telegram_chat_id") or "")
        if not chat_id:
            return None
        try:
            return self.telegram_send_message(chat_id, text)
        except Exception as exc:
            event = DoraEvent(job_id=job.id, type="notification_failed", source="gateway", payload={"error": str(exc)})
            self.store.save_event(event)
            return {"ok": False, "error": str(exc)}

    def _request_approvals(self, job: DoraJob, approval_actions: list[str]) -> list[dict[str, Any]]:
        created = []
        for action in approval_actions:
            params: dict[str, Any] = {"input": job.input, "source": job.source}
            if action == "cloud":
                params["estimated_cost_usd"] = float(job.metadata.get("estimated_cost_usd") or 0)
                params["provider"] = self.config.cloud_provider or "cloud"
            approval = DoraApproval(
                job_id=job.id,
                action=action,
                params=params,
                source="telegram" if job.source == "telegram" else "dora",
            )
            self.store.save_approval(approval)
            created.append(approval.to_dict())
        self.store.update_job_status(job.id, "awaiting_approval")
        self._notify_job(
            job,
            "A Dora precisa de aprovacao para continuar.\n"
            + f"Job: {job.id}\n"
            + "Acoes: "
            + ", ".join(approval_actions)
            + "\n"
            + "\n".join(f"/approve {approval['id']} ou /deny {approval['id']}" for approval in created),
        )
        return created

    def _approval_actions_still_required(self, job: DoraJob, approval_actions: list[str]) -> list[str]:
        required = sorted(set(approval_actions))
        if not required:
            return []
        approved = {
            str(item.get("action"))
            for item in self.store.list_approvals(status="approved", job_id=job.id, limit=100)
        }
        return [action for action in required if action not in approved]

    def _ensure_pending_approvals(self, job: DoraJob, approval_actions: list[str]) -> list[dict[str, Any]]:
        still_required = self._approval_actions_still_required(job, approval_actions)
        if not still_required:
            return []
        pending = self.store.list_approvals(status="pending", job_id=job.id, limit=100)
        pending_actions = {str(item.get("action")) for item in pending}
        missing = [action for action in still_required if action not in pending_actions]
        created = self._request_approvals(job, missing) if missing else []
        if still_required and not missing:
            self.store.update_job_status(job.id, "awaiting_approval")
            self._notify_job(
                job,
                "A Dora ainda aguarda aprovacao.\n"
                + "\n".join(f"/approve {approval['id']} ou /deny {approval['id']}" for approval in pending if approval.get("action") in still_required),
            )
        return created + [approval for approval in pending if approval.get("action") in still_required]

    def resolve_approval(self, approval_id: str, status: str, reason: str = "") -> DoraApproval | None:
        if status not in {"approved", "denied"}:
            raise ValueError("approval status must be approved or denied")
        approval = self.store.update_approval_status(approval_id, status, reason)
        if approval is None:
            return None
        if status == "denied":
            self.store.update_job_status(approval.job_id, "canceled")
            return approval
        remaining = self.store.list_approvals(status="pending", job_id=approval.job_id, limit=100)
        denied = self.store.list_approvals(status="denied", job_id=approval.job_id, limit=100)
        if not remaining and not denied:
            self.store.update_job_status(approval.job_id, "queued")
        return approval

    def _finish_job(self, job: DoraJob, result: DoraResult) -> dict[str, Any]:
        for raw_event in result.events:
            if isinstance(raw_event, dict):
                self.store.save_event(DoraEvent.from_picoclaw(raw_event.get("payload", raw_event), job_id=job.id))
        status = "completed" if result.success else "failed"
        self.store.update_job_status(job.id, status)
        response = result.response or result.error or "Job finalizado sem resposta textual."
        self._notify_job(job, response[:3500])
        return {"job": self.store.get_job(job.id).to_dict() if self.store.get_job(job.id) else job.to_dict(), "result": result.to_dict()}

    def dispatch_worker_job(self, job: DoraJob, node: DoraNode, *, timeout: int = 300) -> DoraResult:
        worker_url = str(node.metadata.get("worker_url") or "").rstrip("/")
        if not worker_url:
            return DoraResult(job_id=job.id, success=False, error=f"Worker {node.node_id} has no worker_url metadata")
        payload = json.dumps({"job": job.to_dict(), "timeout": timeout}, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.config.worker_token:
            headers["Authorization"] = f"Bearer {self.config.worker_token}"
        request = urllib.request.Request(
            f"{worker_url}/run",
            data=payload,
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout + 10) as response:
            raw = json.loads(response.read().decode("utf-8"))
        result_payload = raw.get("result") if isinstance(raw, dict) else None
        if not isinstance(result_payload, dict):
            return DoraResult(job_id=job.id, success=False, error="Worker returned an invalid result payload")
        return DoraResult(
            job_id=str(result_payload.get("job_id") or job.id),
            success=bool(result_payload.get("success")),
            response=str(result_payload.get("response") or ""),
            events=result_payload.get("events") if isinstance(result_payload.get("events"), list) else [],
            error=str(result_payload.get("error") or ""),
            provider=str(result_payload.get("provider") or ""),
            model=str(result_payload.get("model") or ""),
        )

    def run_cloud_job(self, job: DoraJob) -> DoraResult:
        metadata = dict(job.metadata)
        metadata["max_mode"] = True
        if self.config.cloud_provider and self.config.cloud_provider != "cloud":
            metadata["max_provider"] = self.config.cloud_provider
        cloud_job = DoraJob.from_dict({**job.to_dict(), "metadata": metadata})
        result = run_picoclaw_job(cloud_job)
        result.provider = result.provider or self.config.cloud_provider or "cloud"
        result.model = result.model or "cloud"
        return result

    def process_next_job(self) -> dict[str, Any]:
        job = self.store.next_queued_job()
        if job is None:
            return {"ok": True, "processed": False, "reason": "no queued jobs"}
        decision = route_job(job, nodes=self.known_nodes(), cloud_available=self.config.cloud_available)
        self.store.save_router_decision(decision)

        if decision.required_approvals:
            if decision.estimated_cost_usd:
                job.metadata["estimated_cost_usd"] = decision.estimated_cost_usd
                self.store.save_job(job)
            approvals = self._ensure_pending_approvals(job, decision.required_approvals)
            if approvals:
                return {"ok": True, "processed": True, "job": job.to_dict(), "decision": decision.to_dict(), "approvals": approvals}

        if decision.target in {"local", "gateway"} and self.config.local_execution:
            claimed_job = self.store.claim_job(job.id, "running")
            if claimed_job is None:
                return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "job was already claimed"}
            job = claimed_job
            result = run_picoclaw_job(job)
            return {"ok": True, "processed": True, "decision": decision.to_dict(), **self._finish_job(job, result)}

        if decision.target == "worker":
            worker_node = _node_by_id(self.known_nodes(), decision.node_id)
            if worker_node is None:
                return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "worker node is unavailable"}
            if not worker_node.metadata.get("worker_url"):
                return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "worker dispatch is waiting for worker_url metadata"}
            claimed_job = self.store.claim_job(job.id, "running")
            if claimed_job is None:
                return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "job was already claimed"}
            job = claimed_job
            try:
                result = self.dispatch_worker_job(job, worker_node)
            except Exception as exc:
                failed_job, should_retry = self.store.record_job_failure(job.id, str(exc), max_retries=self.config.max_retries)
                self.store.save_event(
                    DoraEvent(
                        job_id=job.id,
                        type="worker_dispatch_failed",
                        source="gateway",
                        payload={
                            "error": str(exc),
                            "retry": should_retry,
                            "retry_count": (failed_job.metadata.get("retry_count") if failed_job else 0),
                        },
                    )
                )
                if should_retry:
                    return {
                        "ok": True,
                        "processed": False,
                        "job": failed_job.to_dict() if failed_job else job.to_dict(),
                        "decision": decision.to_dict(),
                        "reason": "worker dispatch failed; job requeued",
                    }
                result = DoraResult(job_id=job.id, success=False, error=str(exc))
            return {"ok": True, "processed": True, "decision": decision.to_dict(), **self._finish_job(job, result)}

        if decision.target == "cloud":
            claimed_job = self.store.claim_job(job.id, "running")
            if claimed_job is None:
                return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "job was already claimed"}
            job = claimed_job
            result = self.run_cloud_job(job)
            return {"ok": True, "processed": True, "decision": decision.to_dict(), **self._finish_job(job, result)}

        return {"ok": True, "processed": False, "job": job.to_dict(), "decision": decision.to_dict(), "reason": "queued for later"}
