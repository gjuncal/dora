from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Literal


CONTRACT_VERSION = "1.0"

DoraJobSource = Literal["desktop", "telegram", "automation", "gateway", "worker"]
DoraJobStatus = Literal["queued", "awaiting_approval", "running", "completed", "failed", "canceled"]
DoraNodeRole = Literal["local", "gateway", "worker", "cloud"]
DoraNodeStatus = Literal["online", "offline", "busy", "unknown"]
DoraApprovalStatus = Literal["pending", "approved", "denied", "expired"]
DoraRouteTarget = Literal["local", "gateway", "worker", "cloud", "queue"]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ensure_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _coerce_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("expected list")
    return [str(item).strip() for item in value if str(item).strip()]


@dataclass
class DoraJob:
    input: str
    source: DoraJobSource = "desktop"
    intent: str = "chat"
    role: str = "developer"
    id: str = field(default_factory=lambda: "job_" + uuid.uuid4().hex[:12])
    version: str = CONTRACT_VERSION
    status: DoraJobStatus = "queued"
    required_capabilities: list[str] = field(default_factory=list)
    approval_policy: str = "auto"
    preferred_node: str = ""
    fallbacks: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: int = field(default_factory=_now_ms)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DoraJob":
        if not isinstance(raw, dict):
            raise ValueError("DoraJob payload must be an object")
        return cls(
            id=str(raw.get("id") or "job_" + uuid.uuid4().hex[:12]),
            version=str(raw.get("version") or CONTRACT_VERSION),
            input=_ensure_str(raw.get("input"), "input"),
            source=raw.get("source", "desktop"),
            intent=str(raw.get("intent") or "chat"),
            role=str(raw.get("role") or "developer"),
            status=raw.get("status", "queued"),
            required_capabilities=_coerce_list(raw.get("required_capabilities")),
            approval_policy=str(raw.get("approval_policy") or "auto"),
            preferred_node=str(raw.get("preferred_node") or ""),
            fallbacks=_coerce_list(raw.get("fallbacks")),
            metadata=raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
            created_at=int(raw.get("created_at") or _now_ms()),
        )


@dataclass
class DoraEvent:
    job_id: str
    type: str
    id: str = field(default_factory=lambda: "evt_" + uuid.uuid4().hex[:12])
    version: str = CONTRACT_VERSION
    timestamp: int = field(default_factory=_now_ms)
    source: str = "picoclaw"
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_picoclaw(cls, event: dict[str, Any], *, job_id: str) -> "DoraEvent":
        if not isinstance(event, dict):
            raise ValueError("Picoclaw event must be an object")
        event_type = str(event.get("type") or ("final" if "response" in event else "message"))
        return cls(job_id=job_id, type=event_type, source="picoclaw", payload=dict(event))


@dataclass
class DoraApproval:
    job_id: str
    action: str
    params: dict[str, Any]
    id: str = field(default_factory=lambda: "appr_" + uuid.uuid4().hex[:12])
    version: str = CONTRACT_VERSION
    status: DoraApprovalStatus = "pending"
    reason: str = ""
    requested_at: int = field(default_factory=_now_ms)
    expires_at: int = field(default_factory=lambda: _now_ms() + 15 * 60 * 1000)
    source: str = "dora"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DoraApproval":
        if not isinstance(raw, dict):
            raise ValueError("DoraApproval payload must be an object")
        return cls(
            id=str(raw.get("id") or "appr_" + uuid.uuid4().hex[:12]),
            version=str(raw.get("version") or CONTRACT_VERSION),
            job_id=_ensure_str(raw.get("job_id"), "job_id"),
            action=_ensure_str(raw.get("action"), "action"),
            params=raw.get("params") if isinstance(raw.get("params"), dict) else {},
            status=raw.get("status", "pending"),
            reason=str(raw.get("reason") or ""),
            requested_at=int(raw.get("requested_at") or _now_ms()),
            expires_at=int(raw.get("expires_at") or (_now_ms() + 15 * 60 * 1000)),
            source=str(raw.get("source") or "dora"),
        )


@dataclass
class DoraNode:
    node_id: str
    role: DoraNodeRole
    capabilities: list[str] = field(default_factory=list)
    status: DoraNodeStatus = "unknown"
    label: str = ""
    last_heartbeat: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DoraNode":
        if not isinstance(raw, dict):
            raise ValueError("DoraNode payload must be an object")
        return cls(
            node_id=_ensure_str(raw.get("node_id"), "node_id"),
            role=raw.get("role", "local"),
            capabilities=_coerce_list(raw.get("capabilities")),
            status=raw.get("status", "unknown"),
            label=str(raw.get("label") or ""),
            last_heartbeat=int(raw.get("last_heartbeat") or 0),
            metadata=raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
        )


@dataclass
class DoraRouterDecision:
    job_id: str
    target: DoraRouteTarget
    node_id: str
    decision_reason: str
    required_approvals: list[str] = field(default_factory=list)
    fallbacks: list[str] = field(default_factory=list)
    estimated_cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DoraResult:
    job_id: str
    success: bool
    response: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    provider: str = ""
    model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
