from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .subturn import SubTurnLLM, SubTurnRequest, SubTurnResult, run_subturn


@dataclass(frozen=True)
class SwarmLiteConfig:
    enabled: bool = False
    parallel_llm_calls: bool = False
    max_agents_per_task: int = 3
    max_iterations: int = 4
    planner_budget_tokens: int = 600
    worker_budget_tokens: int = 1200
    critic_budget_tokens: int = 500

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SwarmStep:
    agent: str
    text: str
    success: bool
    model: str = ""
    error: str = ""


@dataclass(frozen=True)
class SwarmLiteResult:
    text: str
    decision: str
    success: bool
    iterations: int
    steps: list[SwarmStep]
    error: str = ""


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1", "on"}:
            return True
        if lowered in {"false", "no", "0", "off"}:
            return False
    return default


def _coerce_int(value: Any, default: int, *, minimum: int = 1) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, parsed)


def parse_swarm_lite_config(raw: dict[str, Any] | None) -> SwarmLiteConfig:
    raw = raw or {}
    defaults = SwarmLiteConfig()
    return SwarmLiteConfig(
        enabled=_coerce_bool(raw.get("enabled"), defaults.enabled),
        parallel_llm_calls=_coerce_bool(raw.get("parallel_llm_calls"), defaults.parallel_llm_calls),
        max_agents_per_task=_coerce_int(raw.get("max_agents_per_task"), defaults.max_agents_per_task, minimum=1),
        max_iterations=_coerce_int(raw.get("max_iterations"), defaults.max_iterations, minimum=1),
        planner_budget_tokens=_coerce_int(raw.get("planner_budget_tokens"), defaults.planner_budget_tokens, minimum=100),
        worker_budget_tokens=_coerce_int(raw.get("worker_budget_tokens"), defaults.worker_budget_tokens, minimum=100),
        critic_budget_tokens=_coerce_int(raw.get("critic_budget_tokens"), defaults.critic_budget_tokens, minimum=100),
    )


def _yaml_scalar(raw: str) -> Any:
    value = raw.strip().strip('"').strip("'")
    lowered = value.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    try:
        return int(value)
    except ValueError:
        return value


def _extract_top_level_mapping(text: str, section_name: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    in_section = False
    base_indent: int | None = None

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))

        if not in_section:
            if stripped == f"{section_name}:":
                in_section = True
                base_indent = indent
            continue

        if base_indent is not None and indent <= base_indent:
            break
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        result[key.strip()] = _yaml_scalar(value)

    return result


def load_swarm_lite_config(config_path: str | Path) -> SwarmLiteConfig:
    path = Path(config_path)
    if not path.exists():
        return SwarmLiteConfig()
    raw = _extract_top_level_mapping(path.read_text(encoding="utf-8"), "local_micro_swarm")
    return parse_swarm_lite_config(raw)


def parse_critic_decision(text: str) -> str:
    lowered = str(text or "").strip().lower()
    if lowered.startswith("accept"):
        return "accept"
    if lowered.startswith("revise"):
        return "revise"
    if lowered.startswith("escalate"):
        return "escalate"
    return "accept"


def run_swarm_lite(
    *,
    message: str,
    role: str,
    config: SwarmLiteConfig,
    llm: SubTurnLLM,
    context: str = "",
    model_profile: str = "",
) -> SwarmLiteResult:
    if not config.enabled:
        return SwarmLiteResult(text="", decision="disabled", success=False, iterations=0, steps=[], error="disabled")
    if not message.strip():
        return SwarmLiteResult(text="", decision="error", success=False, iterations=0, steps=[], error="empty_message")

    steps: list[SwarmStep] = []

    planner = run_subturn(
        SubTurnRequest(
            role=role,
            persona="planner",
            prompt=f"Create a short plan for this task:\n{message}",
            context=context,
            model_profile=model_profile,
            token_budget=config.planner_budget_tokens,
        ),
        llm,
    )
    steps.append(SwarmStep("planner", planner.text, planner.success, planner.model, planner.error))
    if not planner.success:
        return SwarmLiteResult(text="", decision="error", success=False, iterations=0, steps=steps, error=planner.error)

    worker_answer = ""
    critic_decision = "revise"
    last_error = ""
    max_iterations = max(1, config.max_iterations)
    for iteration in range(1, max_iterations + 1):
        worker_context = "\n\n".join(part for part in [context, f"Planner plan:\n{planner.text}", worker_answer] if part)
        worker = run_subturn(
            SubTurnRequest(
                role=role,
                persona="worker",
                prompt=f"Answer the user task without tools:\n{message}",
                context=worker_context,
                model_profile=model_profile,
                token_budget=config.worker_budget_tokens,
            ),
            llm,
        )
        steps.append(SwarmStep("worker", worker.text, worker.success, worker.model, worker.error))
        if not worker.success:
            return SwarmLiteResult(text="", decision="error", success=False, iterations=iteration, steps=steps, error=worker.error)
        worker_answer = worker.text

        critic = run_subturn(
            SubTurnRequest(
                role=role,
                persona="critic",
                prompt=(
                    "Review the worker answer for risk, completeness, and whether tools are required. "
                    "Start with exactly one decision: accept, revise, or escalate.\n\n"
                    f"User task:\n{message}\n\nWorker answer:\n{worker_answer}"
                ),
                context=f"Planner plan:\n{planner.text}",
                model_profile=model_profile,
                token_budget=config.critic_budget_tokens,
            ),
            llm,
        )
        steps.append(SwarmStep("critic", critic.text, critic.success, critic.model, critic.error))
        if not critic.success:
            return SwarmLiteResult(text="", decision="error", success=False, iterations=iteration, steps=steps, error=critic.error)

        critic_decision = parse_critic_decision(critic.text)
        if critic_decision == "accept":
            return SwarmLiteResult(text=worker_answer, decision="accept", success=True, iterations=iteration, steps=steps)
        if critic_decision == "escalate":
            return SwarmLiteResult(text=worker_answer, decision="escalate", success=False, iterations=iteration, steps=steps)

        last_error = critic.text

    return SwarmLiteResult(
        text=worker_answer,
        decision="revise",
        success=False,
        iterations=max_iterations,
        steps=steps,
        error=last_error or "revision_limit_reached",
    )
