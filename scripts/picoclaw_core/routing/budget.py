from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any


def _cap_value(capabilities: Any, key: str, default: float = 0.0) -> float:
    if is_dataclass(capabilities):
        data = asdict(capabilities)
    elif isinstance(capabilities, dict):
        data = capabilities
    else:
        data = getattr(capabilities, "__dict__", {})
    try:
        return float(data.get(key, default) or default)
    except Exception:
        return default


def estimate_cost(
    tokens_in: int,
    tokens_out: int,
    capabilities: Any,
    *,
    cache_hit_tokens: int = 0,
    precision: int = 8,
) -> float:
    input_tokens = max(0, int(tokens_in))
    output_tokens = max(0, int(tokens_out))
    cached_tokens = min(max(0, int(cache_hit_tokens)), input_tokens)
    billable_input_tokens = input_tokens - cached_tokens

    input_cost = _cap_value(capabilities, "input_cost_per_million")
    output_cost = _cap_value(capabilities, "output_cost_per_million")
    cache_cost = _cap_value(capabilities, "cache_hit_cost_per_million")

    total = (
        (billable_input_tokens / 1_000_000.0) * input_cost
        + (cached_tokens / 1_000_000.0) * cache_cost
        + (output_tokens / 1_000_000.0) * output_cost
    )
    return round(total, int(precision))


def budget_allows(estimated_cost_usd: float, max_cost_usd: float | None) -> bool:
    if max_cost_usd is None:
        return True
    return float(estimated_cost_usd) <= float(max_cost_usd)
