from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pytest

from picoclaw_core.providers.model_profiles import (  # type: ignore  # noqa: E402
    _parse_profiles_yaml,
    load_model_profiles,
    model_profiles_dict,
)


def test_load_model_profiles_parses_primary_fallbacks_and_budget():
    profiles = _parse_profiles_yaml(
        """
model_profiles:
  local_safe:
    primary: ollama/default
    fallbacks: []
    max_cost_usd: 0
  cheap_agent:
    primary: openrouter/default
    fallbacks:
      - gemini/default
    max_cost_usd: 0.05
"""
    )

    assert profiles["local_safe"].primary == "ollama/default"
    assert profiles["local_safe"].fallbacks == []
    assert profiles["cheap_agent"].fallbacks == ["gemini/default"]
    assert profiles["cheap_agent"].max_cost_usd == 0.05


def test_model_profiles_dict_returns_plain_jsonable_shape():
    assert model_profiles_dict(ROOT / "agent" / "model-profiles.yaml")["local_safe"] == {
        "name": "local_safe",
        "primary": "ollama/default",
        "fallbacks": [],
        "max_cost_usd": 0.0,
    }


def test_load_model_profiles_loads_repo_default_profiles():
    profiles = load_model_profiles(ROOT / "agent" / "model-profiles.yaml")

    assert profiles["cheap_agent"].primary == "openrouter/default"
    assert profiles["cheap_agent"].fallbacks == ["gemini/default"]


def test_load_model_profiles_reports_missing_primary():
    with pytest.raises(ValueError, match="must define primary"):
        _parse_profiles_yaml(
            """
model_profiles:
  broken:
    fallbacks: []
"""
        )


def test_load_model_profiles_missing_file_returns_empty():
    assert load_model_profiles(ROOT / "tests" / "_missing_model_profiles.yaml") == {}
