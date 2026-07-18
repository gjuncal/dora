from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Literal


TASK_CONTRACT_VERSION = "2.0"

DoraTaskStatus = Literal[
    "draft",
    "planned",
    "running",
    "blocked",
    "completed",
    "failed",
    "canceled",
]
DoraTaskStepStatus = Literal[
    "pending",
    "running",
    "awaiting_approval",
    "completed",
    "failed",
    "canceled",
]


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class DoraTaskStep:
    """One planned unit of work in a DoraTask. tool="" means a manual/no-op checkpoint
    step (marked completed immediately) rather than a tool dispatch.
    """

    description: str
    tool: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: "step_" + uuid.uuid4().hex[:10])
    status: DoraTaskStepStatus = "pending"
    result: dict[str, Any] | None = None
    approval_id: str | None = None
    error: str = ""
    started_at: int | None = None
    completed_at: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DoraTaskStep":
        if not isinstance(raw, dict):
            raise ValueError("DoraTaskStep payload must be an object")
        return cls(
            id=str(raw.get("id") or "step_" + uuid.uuid4().hex[:10]),
            description=str(raw.get("description") or ""),
            tool=str(raw.get("tool") or ""),
            tool_args=raw.get("tool_args") if isinstance(raw.get("tool_args"), dict) else {},
            status=raw.get("status", "pending"),
            result=raw.get("result") if isinstance(raw.get("result"), dict) else None,
            approval_id=raw.get("approval_id"),
            error=str(raw.get("error") or ""),
            started_at=raw.get("started_at"),
            completed_at=raw.get("completed_at"),
        )


@dataclass
class DoraTask:
    """A goal decomposed into an ordered list of DoraTaskStep, with a persistent
    checkpoint (current_step_index + per-step status) so it can be resumed after
    a crash without repeating already-completed steps.
    """

    goal: str
    id: str = field(default_factory=lambda: "task_" + uuid.uuid4().hex[:12])
    version: str = TASK_CONTRACT_VERSION
    project: str = "general"
    role: str = "developer"
    permission_profile: str = "dev"
    status: DoraTaskStatus = "draft"
    steps: list[DoraTaskStep] = field(default_factory=list)
    current_step_index: int = 0
    created_at: int = field(default_factory=_now_ms)
    updated_at: int = field(default_factory=_now_ms)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "goal": self.goal,
            "project": self.project,
            "role": self.role,
            "permission_profile": self.permission_profile,
            "status": self.status,
            "steps": [step.to_dict() for step in self.steps],
            "current_step_index": self.current_step_index,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DoraTask":
        if not isinstance(raw, dict):
            raise ValueError("DoraTask payload must be an object")
        steps_raw = raw.get("steps")
        steps = [DoraTaskStep.from_dict(item) for item in steps_raw] if isinstance(steps_raw, list) else []
        return cls(
            id=str(raw.get("id") or "task_" + uuid.uuid4().hex[:12]),
            version=str(raw.get("version") or TASK_CONTRACT_VERSION),
            goal=str(raw.get("goal") or ""),
            project=str(raw.get("project") or "general"),
            role=str(raw.get("role") or "developer"),
            permission_profile=str(raw.get("permission_profile") or "dev"),
            status=raw.get("status", "draft"),
            steps=steps,
            current_step_index=int(raw.get("current_step_index") or 0),
            created_at=int(raw.get("created_at") or _now_ms()),
            updated_at=int(raw.get("updated_at") or _now_ms()),
            metadata=raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
        )
