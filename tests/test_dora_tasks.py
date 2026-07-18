"""Tests for WP-05 (Hermes/Claw task orchestrator): DoraTask model, store, and orchestrator."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from dora_core.orchestrator import (  # type: ignore  # noqa: E402
    PlanningError,
    _extract_json_array,
    approve_task_step,
    cancel_task,
    create_task,
    default_llm_planner,
    plan_task,
    resume_task,
    run_task,
    validate_plan_steps,
)
from dora_core.store import DoraStore  # type: ignore  # noqa: E402
from dora_core.tasks import DoraTask, DoraTaskStep  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402


def _manual_steps():
    return [
        {"description": "read a file", "tool": "file_read", "tool_args": {"path": "a.txt"}},
        {"description": "write a file", "tool": "file_write", "tool_args": {"path": "b.txt", "content": "x"}},
    ]


def _fake_planner(steps):
    def planner(goal, role):
        return validate_plan_steps(steps)
    return planner


@pytest.fixture
def store(tmp_path):
    return DoraStore(tmp_path / "dora.db")


@pytest.fixture
def stub_dispatch(monkeypatch):
    """Replace picoclaw._dispatch_tool with a call-counting stub so tests don't touch real files."""
    calls: list[tuple[str, dict]] = []

    def fake_dispatch(name, args, role):
        calls.append((name, dict(args)))
        if name == "file_read":
            return {"content": "hello", "path": args.get("path")}
        if name == "file_write":
            return {"written": True, "path": args.get("path")}
        return {"error": f"unhandled tool in test stub: {name}"}

    monkeypatch.setattr(picoclaw, "_dispatch_tool", fake_dispatch)
    return calls


# ── dataclass round-trip ────────────────────────────────────────────────────

def test_task_and_step_round_trip_to_dict_from_dict():
    step = DoraTaskStep(description="do a thing", tool="file_read", tool_args={"path": "x"})
    restored_step = DoraTaskStep.from_dict(step.to_dict())
    assert restored_step.id == step.id
    assert restored_step.tool == "file_read"

    task = DoraTask(goal="test goal", steps=[step])
    restored = DoraTask.from_dict(task.to_dict())
    assert restored.id == task.id
    assert restored.goal == "test goal"
    assert len(restored.steps) == 1
    assert restored.steps[0].tool == "file_read"


# ── store ────────────────────────────────────────────────────────────────────

def test_store_persists_and_lists_tasks(store):
    task = DoraTask(goal="g1", project="mestrado")
    store.save_task(task)

    fetched = store.get_task(task.id)
    assert fetched is not None
    assert fetched.goal == "g1"

    task.status = "planned"
    store.save_task(task)
    assert store.get_task(task.id).status == "planned"

    other = DoraTask(goal="g2", project="dev")
    store.save_task(other)

    assert {t["id"] for t in store.list_tasks()} == {task.id, other.id}
    assert [t["id"] for t in store.list_tasks(project="mestrado")] == [task.id]
    assert [t["id"] for t in store.list_tasks(status="planned")] == [task.id]


def test_get_task_returns_none_for_unknown_id(store):
    assert store.get_task("does-not-exist") is None


# ── planning ─────────────────────────────────────────────────────────────────

def test_validate_plan_steps_rejects_bad_shapes():
    with pytest.raises(PlanningError):
        validate_plan_steps([])
    with pytest.raises(PlanningError):
        validate_plan_steps(["not a dict"])
    with pytest.raises(PlanningError):
        validate_plan_steps([{"tool": "file_read"}])  # missing description
    with pytest.raises(PlanningError):
        validate_plan_steps([{"description": "x", "tool_args": "not a dict"}])


def test_create_task_starts_as_draft_with_no_steps(store):
    task = create_task(store, "do something", project="dev", role="developer", permission_profile="dev")
    assert task.status == "draft"
    assert task.steps == []
    assert store.get_task(task.id).status == "draft"


def test_plan_task_with_manual_steps_moves_to_planned(store):
    task = create_task(store, "goal")
    planned = plan_task(store, task.id, steps=_manual_steps())
    assert planned.status == "planned"
    assert [s.tool for s in planned.steps] == ["file_read", "file_write"]


def test_plan_task_with_fake_planner_moves_to_planned(store):
    task = create_task(store, "goal")
    planned = plan_task(store, task.id, planner=_fake_planner(_manual_steps()))
    assert planned.status == "planned"
    assert len(planned.steps) == 2


def test_plan_task_records_failure_when_planner_raises(store):
    def broken_planner(goal, role):
        raise PlanningError("model refused to plan")

    task = create_task(store, "goal")
    planned = plan_task(store, task.id, planner=broken_planner)
    assert planned.status == "failed"
    assert planned.metadata["planning_error"] == "model refused to plan"


def test_plan_task_raises_for_unknown_task(store):
    with pytest.raises(ValueError):
        plan_task(store, "no-such-task", steps=_manual_steps())


# ── default_llm_planner: JSON extraction + retry, LLM mocked ────────────────

def test_extract_json_array_handles_prose_and_fences():
    assert _extract_json_array('here is the plan:\n```json\n[{"description":"a"}]\n```') == [{"description": "a"}]
    assert _extract_json_array("no json here") is None
    assert _extract_json_array("not an array: {}") is None


def test_default_llm_planner_parses_valid_response(monkeypatch):
    monkeypatch.setattr(
        picoclaw, "chat",
        lambda prompt, role, stream=False, persist=False: {
            "response": '[{"description": "step one", "tool": "file_read", "tool_args": {"path": "x"}}]'
        },
    )
    steps = default_llm_planner("goal", "developer")
    assert len(steps) == 1
    assert steps[0].tool == "file_read"


def test_default_llm_planner_retries_once_then_succeeds(monkeypatch):
    responses = iter([
        {"response": "sorry, I can't help with that"},
        {"response": '[{"description": "step one"}]'},
    ])
    monkeypatch.setattr(picoclaw, "chat", lambda *a, **k: next(responses))
    steps = default_llm_planner("goal", "developer")
    assert len(steps) == 1


def test_default_llm_planner_raises_after_two_bad_responses(monkeypatch):
    monkeypatch.setattr(picoclaw, "chat", lambda *a, **k: {"response": "not json"})
    with pytest.raises(PlanningError):
        default_llm_planner("goal", "developer")


# ── run_task: safe steps auto-execute, needs_approval blocks ────────────────

def test_run_task_executes_safe_steps_and_blocks_on_needs_approval(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=_manual_steps())

    result = run_task(store, task.id)

    assert result.status == "blocked"
    assert result.current_step_index == 1
    assert result.steps[0].status == "completed"
    assert result.steps[0].result == {"content": "hello", "path": "a.txt"}
    assert result.steps[1].status == "awaiting_approval"
    assert result.steps[1].approval_id is not None
    assert stub_dispatch == [("file_read", {"path": "a.txt"})]  # file_write NOT dispatched yet

    pending = store.list_approvals(status="pending", job_id=task.id)
    assert len(pending) == 1
    assert pending[0]["action"] == "file_write"


def test_run_task_completes_when_no_step_needs_approval(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=[_manual_steps()[0]])  # only the safe file_read step

    result = run_task(store, task.id)

    assert result.status == "completed"
    assert result.steps[0].status == "completed"


def test_run_task_is_noop_on_draft_or_terminal_tasks(store):
    draft = create_task(store, "goal")
    assert run_task(store, draft.id).status == "draft"

    canceled = create_task(store, "goal")
    plan_task(store, canceled.id, steps=_manual_steps())
    cancel_task(store, canceled.id)
    assert run_task(store, canceled.id).status == "canceled"


def test_run_task_raises_for_unknown_task(store):
    with pytest.raises(ValueError):
        run_task(store, "no-such-task")


# ── resume: idempotent, never re-runs completed steps or duplicates approvals ──

def test_resume_while_blocked_does_not_duplicate_approval_or_rerun_step_one(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=_manual_steps())
    run_task(store, task.id)

    # Simulate calling resume multiple times (e.g. the process was killed and restarted,
    # or the UI polls status and calls resume defensively).
    resumed_once = resume_task(store, task.id)
    resumed_twice = resume_task(store, task.id)

    assert resumed_once.status == "blocked"
    assert resumed_twice.status == "blocked"
    assert stub_dispatch == [("file_read", {"path": "a.txt"})]  # never re-run, file_write never dispatched
    assert len(store.list_approvals(job_id=task.id)) == 1  # exactly one approval, not duplicated


def test_resume_after_simulated_crash_does_not_repeat_completed_step(store, stub_dispatch):
    """Simulate a 3-step task killed mid-step-2: step 1 is checkpointed as completed on
    disk, step 2 never got its checkpoint write. resume() must not re-run step 1.
    """
    steps = _manual_steps() + [{"description": "read again", "tool": "file_read", "tool_args": {"path": "c.txt"}}]
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=steps)

    # Hand-craft the "killed mid-step-2" checkpoint: step 0 completed and persisted,
    # current_step_index still at 0 would re-run it, so advance the index too --
    # that's exactly what run_task's own checkpoint does after each step.
    persisted = store.get_task(task.id)
    persisted.status = "running"
    persisted.steps[0].status = "completed"
    persisted.steps[0].result = {"content": "hello", "path": "a.txt"}
    persisted.current_step_index = 1
    store.save_task(persisted)

    result = resume_task(store, task.id)

    assert result.status == "blocked"  # stops at the needs_approval file_write step
    # Only the two NOT-already-completed steps could have dispatched; step 0 (file_read a.txt)
    # must never appear again.
    assert ("file_read", {"path": "a.txt"}) not in stub_dispatch


# ── approvals ────────────────────────────────────────────────────────────────

def test_approve_task_step_executes_and_continues_to_completion(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=_manual_steps())
    blocked = run_task(store, task.id)
    approval_id = blocked.steps[1].approval_id

    result = approve_task_step(store, task.id, approval_id, True)

    assert result.status == "completed"
    assert result.steps[1].status == "completed"
    assert result.steps[1].result == {"written": True, "path": "b.txt"}
    assert stub_dispatch[-1] == ("file_write", {"path": "b.txt", "content": "x"})
    assert store.get_approval(approval_id).status == "approved"


def test_deny_task_step_fails_the_task_without_dispatching(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=_manual_steps())
    blocked = run_task(store, task.id)
    approval_id = blocked.steps[1].approval_id

    result = approve_task_step(store, task.id, approval_id, False, reason="not now")

    assert result.status == "failed"
    assert result.steps[1].status == "failed"
    assert result.steps[1].error == "not now"
    assert stub_dispatch == [("file_read", {"path": "a.txt"})]  # file_write never dispatched
    assert store.get_approval(approval_id).status == "denied"


def test_approve_task_step_raises_for_unknown_approval(store):
    task = create_task(store, "goal")
    plan_task(store, task.id, steps=_manual_steps())
    with pytest.raises(ValueError):
        approve_task_step(store, task.id, "no-such-approval", True)


def test_approve_task_step_is_idempotent_if_already_resolved(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="dev")
    plan_task(store, task.id, steps=_manual_steps())
    blocked = run_task(store, task.id)
    approval_id = blocked.steps[1].approval_id

    first = approve_task_step(store, task.id, approval_id, True)
    assert first.status == "completed"
    dispatch_count_after_first = len(stub_dispatch)

    # Approving again should not re-dispatch the tool a second time.
    second = approve_task_step(store, task.id, approval_id, True)
    assert len(stub_dispatch) == dispatch_count_after_first
    assert second.status == "completed"


# ── policy integration: profile can turn needs_approval into a hard block ───

def test_step_blocked_by_permission_profile_fails_task_without_dispatch(store, stub_dispatch):
    task = create_task(store, "goal", permission_profile="read_only")
    plan_task(store, task.id, steps=_manual_steps())

    result = run_task(store, task.id)

    assert result.status == "failed"
    assert result.steps[0].status == "completed"  # file_read is still allowed under read_only
    assert result.steps[1].status == "failed"
    assert "blocked" in result.steps[1].error.lower()
    assert stub_dispatch == [("file_read", {"path": "a.txt"})]  # file_write never dispatched


# ── cancel ───────────────────────────────────────────────────────────────────

def test_cancel_task_sets_status_and_records_reason(store):
    task = create_task(store, "goal")
    plan_task(store, task.id, steps=_manual_steps())
    result = cancel_task(store, task.id, reason="no longer needed")
    assert result.status == "canceled"
    assert result.metadata["canceled_reason"] == "no longer needed"


def test_cancel_task_raises_for_unknown_task(store):
    with pytest.raises(ValueError):
        cancel_task(store, "no-such-task")


# ── manual step with no tool: completes as a no-op checkpoint ───────────────

def test_step_with_no_tool_completes_immediately(store, stub_dispatch):
    task = create_task(store, "goal")
    plan_task(store, task.id, steps=[{"description": "manual checkpoint, no tool", "tool": ""}])
    result = run_task(store, task.id)
    assert result.status == "completed"
    assert result.steps[0].status == "completed"
    assert stub_dispatch == []
