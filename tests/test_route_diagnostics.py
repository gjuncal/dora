from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.routing.diagnostics import (  # type: ignore  # noqa: E402
    local_route_diagnostic,
    max_route_diagnostic,
)


def test_max_route_diagnostic_applies_provider_override():
    result = max_route_diagnostic(
        role="developer",
        complexity_score=4,
        provider_order=["openrouter", "gemini"],
        max_provider="gemini",
        model_profile="cheap_agent",
        provider_models={"openrouter": "or-model", "gemini": "gemini-model"},
    )

    assert result["provider"] == "gemini"
    assert result["model"] == "gemini-model"
    assert result["provider_order"] == ["gemini", "openrouter"]
    assert result["model_profile"] == "cheap_agent"


def test_max_route_diagnostic_reports_unknown_profile():
    result = max_route_diagnostic(
        role="developer",
        complexity_score=4,
        provider_order=[],
        max_provider=None,
        model_profile="missing",
        provider_models={"openrouter": "or-model"},
    )

    assert result["error"] == "unknown_model_profile"
    assert result["provider_order"] == []


def test_local_route_diagnostic_shape():
    result = local_route_diagnostic(
        role="developer",
        complexity_score=2,
        tier="tier3",
        model="gemma",
        provider="ollama",
    )

    assert result["role"] == "developer"
    assert result["agent"] == "developer"
    assert result["tier"] == "tier3"
    assert result["model_profile"] == "local_safe"
