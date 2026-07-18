import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.orchestration.swarm import (
    SwarmLiteConfig,
    load_swarm_lite_config,
    parse_critic_decision,
    parse_swarm_lite_config,
    run_swarm_lite,
)
from picoclaw_core.orchestration.subturn import SubTurnRequest, SubTurnResult, build_subturn_messages, run_subturn


def test_swarm_lite_config_defaults_are_safe():
    config = parse_swarm_lite_config(None)

    assert config.enabled is False
    assert config.parallel_llm_calls is False
    assert config.max_agents_per_task == 3
    assert config.max_iterations == 4


def test_swarm_lite_config_coerces_values():
    config = parse_swarm_lite_config(
        {
            "enabled": "true",
            "parallel_llm_calls": "false",
            "max_agents_per_task": "5",
            "max_iterations": "0",
            "planner_budget_tokens": "50",
            "worker_budget_tokens": "1400",
            "critic_budget_tokens": "700",
        }
    )

    assert config.enabled is True
    assert config.parallel_llm_calls is False
    assert config.max_agents_per_task == 5
    assert config.max_iterations == 1
    assert config.planner_budget_tokens == 100
    assert config.worker_budget_tokens == 1400
    assert config.critic_budget_tokens == 700


def test_load_swarm_lite_config_from_openclaw_config():
    config = load_swarm_lite_config(ROOT / "agent" / "openclaw.config.yaml")

    assert config.enabled is True
    assert config.parallel_llm_calls is False
    assert config.max_agents_per_task == 3
    assert config.max_iterations == 4
    assert config.planner_budget_tokens == 600
    assert config.worker_budget_tokens == 1200
    assert config.critic_budget_tokens == 500


def test_subturn_builds_toolless_messages():
    request = SubTurnRequest(
        role="developer",
        persona="planner",
        prompt="Create a short plan.",
        context="Existing context",
        model_profile="local_safe",
        token_budget=300,
    )

    messages = build_subturn_messages(request)

    assert messages[0]["role"] == "system"
    assert "Do not call tools" in messages[0]["content"]
    assert "local_safe" in messages[0]["content"]
    assert "Existing context" in messages[1]["content"]
    assert "Create a short plan." in messages[1]["content"]


def test_run_subturn_uses_fake_llm_and_estimates_tokens():
    captured = {}

    def fake_llm(messages, request):
        captured["messages"] = messages
        captured["request"] = request
        return SubTurnResult(text="Plan then answer.", success=True, model="fake-model")

    request = SubTurnRequest(role="developer", persona="planner", prompt="Plan this.", token_budget=300)
    result = run_subturn(request, fake_llm)

    assert result.success is True
    assert result.model == "fake-model"
    assert result.tokens_estimated == 3
    assert captured["request"] == request
    assert "Do not call tools" in captured["messages"][0]["content"]


def test_run_subturn_fails_closed_for_invalid_prompt():
    result = run_subturn(SubTurnRequest(role="developer", persona="worker", prompt=""), lambda *_args: "unused")

    assert result.success is False
    assert result.error == "empty_prompt"


def test_parse_critic_decision_defaults_to_accept():
    assert parse_critic_decision("accept: good") == "accept"
    assert parse_critic_decision("revise: missing detail") == "revise"
    assert parse_critic_decision("escalate: needs tools") == "escalate"
    assert parse_critic_decision("looks fine") == "accept"


def test_run_swarm_lite_accepts_good_answer():
    calls: list[str] = []

    def fake_llm(_messages, request):
      calls.append(request.persona)
      if request.persona == "planner":
          return "1. Answer directly."
      if request.persona == "worker":
          return "Final answer."
      return "accept: complete"

    result = run_swarm_lite(
        message="Explain this.",
        role="developer",
        config=SwarmLiteConfig(enabled=True),
        llm=fake_llm,
    )

    assert result.success is True
    assert result.decision == "accept"
    assert result.text == "Final answer."
    assert result.iterations == 1
    assert calls == ["planner", "worker", "critic"]


def test_run_swarm_lite_revises_until_limit():
    def fake_llm(_messages, request):
        if request.persona == "planner":
            return "Plan."
        if request.persona == "worker":
            return "Draft."
        return "revise: add more detail"

    result = run_swarm_lite(
        message="Explain this.",
        role="developer",
        config=SwarmLiteConfig(enabled=True, max_iterations=2),
        llm=fake_llm,
    )

    assert result.success is False
    assert result.decision == "revise"
    assert result.iterations == 2
    assert [step.agent for step in result.steps] == ["planner", "worker", "critic", "worker", "critic"]
