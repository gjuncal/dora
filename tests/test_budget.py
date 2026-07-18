from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import ProviderCapabilities  # type: ignore  # noqa: E402
from picoclaw_core.routing.budget import budget_allows, estimate_cost  # type: ignore  # noqa: E402


def test_estimate_cost_returns_zero_for_local_or_missing_costs():
    caps = ProviderCapabilities(input_cost_per_million=0.0, output_cost_per_million=0.0)

    assert estimate_cost(10_000, 2_000, caps) == 0.0
    assert estimate_cost(10_000, 2_000, {}) == 0.0


def test_estimate_cost_uses_per_million_token_prices():
    caps = ProviderCapabilities(
        input_cost_per_million=0.25,
        output_cost_per_million=1.25,
    )

    assert estimate_cost(1_000_000, 2_000_000, caps) == 2.75
    assert estimate_cost(1_000, 2_000, caps) == 0.00275


def test_estimate_cost_applies_cache_hit_price_to_cached_input_tokens():
    caps = ProviderCapabilities(
        input_cost_per_million=1.0,
        output_cost_per_million=2.0,
        cache_hit_cost_per_million=0.1,
    )

    assert estimate_cost(1_000_000, 500_000, caps, cache_hit_tokens=250_000) == 1.775


def test_estimate_cost_clamps_negative_tokens_and_cache_overflow():
    caps = ProviderCapabilities(input_cost_per_million=1.0, output_cost_per_million=1.0)

    assert estimate_cost(-10, -5, caps) == 0.0
    assert estimate_cost(100, 0, caps, cache_hit_tokens=500) == 0.0


def test_budget_allows_optional_maximum():
    assert budget_allows(0.05, None) is True
    assert budget_allows(0.05, 0.05) is True
    assert budget_allows(0.06, 0.05) is False
