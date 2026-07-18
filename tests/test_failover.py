from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.routing.failover import ProviderCooldowns  # type: ignore  # noqa: E402


def test_provider_cooldown_blocks_after_threshold_and_expires():
    now = 1000.0
    cooldowns = ProviderCooldowns(threshold=2, cooldown_seconds=30, clock=lambda: now)

    cooldowns.record_failure("OpenRouter")
    assert cooldowns.is_blocked("openrouter") is False

    cooldowns.record_failure("openrouter")
    assert cooldowns.is_blocked("openrouter") is True
    assert cooldowns.remaining_seconds("openrouter") == 30

    now = 1031.0
    assert cooldowns.is_blocked("openrouter") is False


def test_provider_cooldown_success_resets_state():
    now = 1000.0
    cooldowns = ProviderCooldowns(threshold=1, cooldown_seconds=30, clock=lambda: now)

    cooldowns.record_failure("gemini")
    assert cooldowns.is_blocked("gemini") is True

    cooldowns.record_success("gemini")
    assert cooldowns.is_blocked("gemini") is False
    assert cooldowns.state("gemini").failure_count == 0


def test_provider_cooldown_can_ignore_non_retriable_failures():
    cooldowns = ProviderCooldowns(threshold=1, cooldown_seconds=30, clock=lambda: 1000.0)

    cooldowns.record_failure("gemini", retriable=False)

    assert cooldowns.is_blocked("gemini") is False
    assert cooldowns.state("gemini").failure_count == 1
