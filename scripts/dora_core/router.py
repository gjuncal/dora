from __future__ import annotations

import re
from typing import Iterable

from .contracts import DoraJob, DoraNode, DoraRouterDecision


SENSITIVE_CAPABILITIES = {
    "shell",
    "file_write",
    "apply_patch",
    "task_create",
    "email_send",
    "calendar_write",
    "cloud",
    "external_api",
}
WORKER_CAPABILITIES = {"gpu", "heavy_rag", "fine_tuning", "local_llm_heavy", "code_tasks"}
DOCUMENT_CAPABILITIES = {"documents", "email", "calendar", "tasks", "light_rag"}

HEAVY_PATTERN = re.compile(
    r"\b(gpu|cuda|rtx|fine[-\s]?tuning|trein(?:o|ar)|rag pesado|large context|"
    r"grande contexto|processamento pesado|benchmark|compile|build)\b",
    re.IGNORECASE,
)
SENSITIVE_PATTERN = re.compile(
    r"\b(shell|terminal|powershell|cmd|execute|executar|aplique|apply_patch|"
    r"write file|salve|enviar email|send email|crie tarefa|task_create|cloud|max mode)\b",
    re.IGNORECASE,
)


def _online(nodes: Iterable[DoraNode], role: str | None = None) -> list[DoraNode]:
    return [
        node
        for node in nodes
        if node.status in {"online", "busy"} and (role is None or node.role == role)
    ]


def _node_with_capability(nodes: Iterable[DoraNode], capabilities: set[str]) -> DoraNode | None:
    for node in _online(nodes):
        if capabilities.intersection(set(node.capabilities)):
            return node
    return None


def _requires_approval(job: DoraJob) -> list[str]:
    caps = set(job.required_capabilities)
    approvals = sorted(caps.intersection(SENSITIVE_CAPABILITIES))
    if job.approval_policy in {"before_write", "always"} and "policy" not in approvals:
        approvals.append("policy")
    if SENSITIVE_PATTERN.search(job.input):
        if "sensitive_intent" not in approvals:
            approvals.append("sensitive_intent")
    return approvals


def route_job(
    job: DoraJob,
    *,
    nodes: list[DoraNode] | None = None,
    cloud_available: bool = False,
) -> DoraRouterDecision:
    """Choose where a Dora job should execute without mutating any state."""
    nodes = nodes or []
    required = set(job.required_capabilities)
    approvals = _requires_approval(job)
    fallbacks = list(job.fallbacks)

    worker = _node_with_capability(nodes, WORKER_CAPABILITIES)
    gateway = next(iter(_online(nodes, "gateway")), None)
    local = next(iter(_online(nodes, "local")), None)

    needs_worker = bool(required.intersection(WORKER_CAPABILITIES)) or bool(HEAVY_PATTERN.search(job.input))
    if needs_worker:
        if worker is not None:
            return DoraRouterDecision(
                job_id=job.id,
                target="worker",
                node_id=worker.node_id,
                decision_reason="Heavy capability requested and a worker is available.",
                required_approvals=approvals,
                fallbacks=fallbacks or ["cloud", "queue"],
            )
        if cloud_available:
            return DoraRouterDecision(
                job_id=job.id,
                target="cloud",
                node_id="cloud",
                decision_reason="Worker unavailable; cloud fallback is available for heavy work.",
                required_approvals=sorted(set(approvals + ["cloud"])),
                fallbacks=fallbacks or ["queue"],
                estimated_cost_usd=0.02,
            )
        return DoraRouterDecision(
            job_id=job.id,
            target="queue",
            node_id="gateway" if gateway else "",
            decision_reason="Heavy work requested but no worker or approved cloud is available.",
            required_approvals=approvals,
            fallbacks=fallbacks or ["worker", "cloud"],
        )

    if job.source == "telegram" and gateway is not None:
        return DoraRouterDecision(
            job_id=job.id,
            target="gateway",
            node_id=gateway.node_id,
            decision_reason="Telegram job can be handled by the always-on gateway.",
            required_approvals=approvals,
            fallbacks=fallbacks or ["local", "cloud"],
        )

    if required.intersection(DOCUMENT_CAPABILITIES) and gateway is not None and job.source != "desktop":
        return DoraRouterDecision(
            job_id=job.id,
            target="gateway",
            node_id=gateway.node_id,
            decision_reason="Light document or organization task can run on the gateway.",
            required_approvals=approvals,
            fallbacks=fallbacks or ["local"],
        )

    if local is not None:
        return DoraRouterDecision(
            job_id=job.id,
            target="local",
            node_id=local.node_id,
            decision_reason="Local Dora runtime is available and no heavy capability is required.",
            required_approvals=approvals,
            fallbacks=fallbacks or ["gateway", "cloud"],
        )

    if gateway is not None:
        return DoraRouterDecision(
            job_id=job.id,
            target="gateway",
            node_id=gateway.node_id,
            decision_reason="Local app is unavailable; gateway can hold or execute the job.",
            required_approvals=approvals,
            fallbacks=fallbacks or ["cloud"],
        )

    return DoraRouterDecision(
        job_id=job.id,
        target="queue",
        node_id="",
        decision_reason="No Dora node is online; job should remain queued.",
        required_approvals=approvals,
        fallbacks=fallbacks or ["local", "gateway"],
    )
