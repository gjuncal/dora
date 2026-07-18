from __future__ import annotations

import json
import pathlib
import re
import sys
import time
from typing import Any, Callable

from .contracts import DoraApproval, DoraEvent
from .store import DoraStore
from .tasks import DoraTask, DoraTaskStep

# picoclaw.py sits next to this package's parent (scripts/); make sure it is importable
# whether this module is loaded as part of `dora_core` or directly via a CLI script.
_SCRIPTS_DIR = str(pathlib.Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import picoclaw  # type: ignore  # noqa: E402


class PlanningError(Exception):
    """Raised when a goal could not be turned into a valid list of DoraTaskStep."""


PLANNER_SYSTEM_PROMPT = (
    "You are a task planner for a local automation agent. Decompose the goal into an "
    "ordered list of concrete steps. Respond with ONLY a JSON array, no prose, no markdown "
    'fences. Each item must look like {"description": "...", "tool": "<tool name or empty>", '
    '"tool_args": {...}}. Prefer these existing tools when applicable: file_read, file_write, '
    "shell, git_diff, run_tests, apply_patch, rag_search, web_search, web_fetch, task_list, "
    "task_create, calendar_list, email_list, email_draft, email_send, excel_create, word_create. "
    "Use tool: \"\" only for a step that needs no tool call. Keep the plan minimal and in "
    "execution order."
)

Planner = Callable[[str, str], list[DoraTaskStep]]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _extract_json_array(text: str) -> list[Any] | None:
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, list) else None


def validate_plan_steps(raw_steps: list[Any]) -> list[DoraTaskStep]:
    if not isinstance(raw_steps, list) or not raw_steps:
        raise PlanningError("Plan must be a non-empty list of steps")
    steps: list[DoraTaskStep] = []
    for item in raw_steps:
        if not isinstance(item, dict):
            raise PlanningError("Each plan step must be an object")
        description = str(item.get("description") or "").strip()
        if not description:
            raise PlanningError("Each plan step needs a non-empty description")
        tool = str(item.get("tool") or "").strip()
        tool_args = item.get("tool_args")
        if tool_args is not None and not isinstance(tool_args, dict):
            raise PlanningError(f"tool_args for step {description!r} must be an object")
        steps.append(DoraTaskStep(description=description, tool=tool, tool_args=dict(tool_args or {})))
    return steps


def default_llm_planner(goal: str, role: str = "developer") -> list[DoraTaskStep]:
    """Ask the local picoclaw chat to decompose `goal` into steps.

    Retries once with a stricter prompt if the first answer is not a valid JSON array of
    steps. Raises PlanningError if both attempts fail -- callers should offer a manual
    --steps-json fallback rather than looping forever on a misbehaving model.
    """
    prompt = f"{PLANNER_SYSTEM_PROMPT}\n\nGoal: {goal}"
    last_error = "unknown error"
    for attempt in range(2):
        result = picoclaw.chat(prompt, role, stream=False, persist=False)
        text = str((result or {}).get("response", ""))
        raw_steps = _extract_json_array(text)
        if raw_steps is None:
            last_error = "planner response did not contain a JSON array"
        else:
            try:
                return validate_plan_steps(raw_steps)
            except PlanningError as exc:
                last_error = str(exc)
        prompt = (
            f"{PLANNER_SYSTEM_PROMPT}\n\nYour previous answer was rejected ({last_error}). "
            f"Respond with ONLY the JSON array this time. Goal: {goal}"
        )
    raise PlanningError(f"Planner failed to produce a valid plan after retry: {last_error}")


def _save_task_event(store: DoraStore, task: DoraTask, event_type: str, payload: dict[str, Any]) -> None:
    store.save_event(DoraEvent(job_id=task.id, type=event_type, source="orchestrator", payload=payload))


def create_task(
    store: DoraStore,
    goal: str,
    *,
    project: str = "general",
    role: str = "developer",
    permission_profile: str = "dev",
) -> DoraTask:
    """Create a draft task. No steps yet -- call plan_task() next."""
    task = DoraTask(goal=goal, project=project, role=role, permission_profile=permission_profile, status="draft")
    store.save_task(task)
    _save_task_event(store, task, "task_created", {"goal": goal, "project": project})
    return task


def plan_task(
    store: DoraStore,
    task_id: str,
    *,
    steps: list[dict[str, Any]] | None = None,
    planner: Planner = default_llm_planner,
) -> DoraTask:
    """Attach an ordered step list to a draft task, moving it to 'planned'.

    Pass `steps` (a manual plan) to skip the LLM planner entirely -- this is the
    fallback path when the model can't be trusted to produce a valid plan.
    """
    task = store.get_task(task_id)
    if task is None:
        raise ValueError(f"Task not found: {task_id}")

    if steps is not None:
        task.steps = validate_plan_steps(steps)
        task.status = "planned"
        store.save_task(task)
        _save_task_event(store, task, "task_planned", {"step_count": len(task.steps), "source": "manual"})
        return task

    try:
        task.steps = planner(task.goal, task.role)
    except PlanningError as exc:
        task.status = "failed"
        task.metadata["planning_error"] = str(exc)
        store.save_task(task)
        _save_task_event(store, task, "task_planning_failed", {"error": str(exc)})
        return task

    task.status = "planned"
    store.save_task(task)
    _save_task_event(store, task, "task_planned", {"step_count": len(task.steps), "source": "llm"})
    return task


def _execute_step(store: DoraStore, task: DoraTask, step: DoraTaskStep) -> str:
    """Execute one step in place. Returns 'completed' | 'failed' | 'awaiting_approval'."""
    step.started_at = step.started_at or _now_ms()

    if not step.tool:
        step.status = "completed"
        step.completed_at = _now_ms()
        _save_task_event(store, task, "step_completed", {"step_id": step.id, "tool": ""})
        return "completed"

    policy = picoclaw._load_policy()
    profiles = picoclaw._load_permission_profiles()
    classification = picoclaw.resolve_tool_decision(step.tool, step.tool_args, policy, task.permission_profile, profiles)

    if classification == "blocked":
        step.status = "failed"
        step.error = f"Tool '{step.tool}' blocked by policy for profile '{task.permission_profile}'"
        step.completed_at = _now_ms()
        _save_task_event(store, task, "step_blocked", {"step_id": step.id, "tool": step.tool, "error": step.error})
        return "failed"

    if classification == "needs_approval":
        approval = DoraApproval(job_id=task.id, action=step.tool, params=step.tool_args, source="orchestrator")
        store.save_approval(approval)
        step.status = "awaiting_approval"
        step.approval_id = approval.id
        _save_task_event(
            store, task, "approval_required",
            {"step_id": step.id, "tool": step.tool, "approval_id": approval.id, "args": step.tool_args},
        )
        return "awaiting_approval"

    return _dispatch_and_record(store, task, step)


def _dispatch_and_record(store: DoraStore, task: DoraTask, step: DoraTaskStep) -> str:
    result = picoclaw._dispatch_tool(step.tool, step.tool_args, task.role)
    step.result = result if isinstance(result, dict) else {"output": result}
    step.completed_at = _now_ms()

    if isinstance(result, dict) and "error" in result:
        step.status = "failed"
        step.error = str(result["error"])
        _save_task_event(store, task, "step_failed", {"step_id": step.id, "tool": step.tool, "error": step.error})
        return "failed"

    step.status = "completed"
    _save_task_event(store, task, "step_completed", {"step_id": step.id, "tool": step.tool, "result": step.result})
    return "completed"


def run_task(store: DoraStore, task_id: str) -> DoraTask:
    """Execute steps in order, checkpointing after every one. Safe to call repeatedly:
    completed steps are skipped, and a step already awaiting approval is left alone
    (call approve_task_step() to resolve it) instead of being re-classified.
    """
    task = store.get_task(task_id)
    if task is None:
        raise ValueError(f"Task not found: {task_id}")
    if task.status not in {"planned", "running", "blocked"}:
        return task

    task.status = "running"
    store.save_task(task)
    _save_task_event(store, task, "task_started", {})

    while task.current_step_index < len(task.steps):
        step = task.steps[task.current_step_index]

        if step.status == "completed":
            task.current_step_index += 1
            continue

        if step.status == "awaiting_approval":
            task.status = "blocked"
            store.save_task(task)
            return task

        outcome = _execute_step(store, task, step)
        store.save_task(task)  # checkpoint: persist step state + index after every step

        if outcome == "completed":
            task.current_step_index += 1
            continue
        if outcome == "awaiting_approval":
            task.status = "blocked"
            store.save_task(task)
            return task
        # outcome == "failed"
        task.status = "failed"
        store.save_task(task)
        _save_task_event(store, task, "task_failed", {"step_id": step.id, "error": step.error})
        return task

    task.status = "completed"
    store.save_task(task)
    _save_task_event(store, task, "task_completed", {})
    return task


def resume_task(store: DoraStore, task_id: str) -> DoraTask:
    """Resume a task after a crash/kill. The checkpoint (current_step_index + per-step
    status) already lives in the store, so this is just run_task() again -- already
    completed steps are skipped, never re-executed.
    """
    return run_task(store, task_id)


def approve_task_step(store: DoraStore, task_id: str, approval_id: str, approved: bool, reason: str = "") -> DoraTask:
    task = store.get_task(task_id)
    if task is None:
        raise ValueError(f"Task not found: {task_id}")

    approval = store.update_approval_status(approval_id, "approved" if approved else "denied", reason)
    if approval is None:
        raise ValueError(f"Approval not found: {approval_id}")

    step = next((s for s in task.steps if s.approval_id == approval_id), None)
    if step is None:
        raise ValueError(f"No step in task {task_id} references approval {approval_id}")
    if step.status != "awaiting_approval":
        return task

    if not approved:
        step.status = "failed"
        step.error = reason or "Denied by user"
        step.completed_at = _now_ms()
        task.status = "failed"
        store.save_task(task)
        _save_task_event(store, task, "step_denied", {"step_id": step.id, "approval_id": approval_id, "reason": reason})
        return task

    outcome = _dispatch_and_record(store, task, step)
    if outcome == "failed":
        task.status = "failed"
        store.save_task(task)
        return task

    task.current_step_index += 1
    task.status = "running"
    store.save_task(task)
    return run_task(store, task_id)


def cancel_task(store: DoraStore, task_id: str, reason: str = "") -> DoraTask:
    task = store.get_task(task_id)
    if task is None:
        raise ValueError(f"Task not found: {task_id}")
    task.status = "canceled"
    if reason:
        task.metadata["canceled_reason"] = reason
    store.save_task(task)
    _save_task_event(store, task, "task_canceled", {"reason": reason})
    return task
