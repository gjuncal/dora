"""Tests for WP-30: single source of truth for local model selection (ROLE_MODELS env vars are
now authoritative for both the low-complexity ROLE_MODELS path AND the tier A/B/C escalation
ladder in agent/openclaw.config.yaml -- previously these could drift independently, which caused
a real 404 earlier this session).
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


def test_tier_a_derives_from_developer_env_var(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL_DEV", "some/new-dev-model:latest")
    tiers = picoclaw._load_openclaw_tiers()
    assert tiers["A"]["model"] == "some/new-dev-model:latest"


def test_tier_b_and_c_derive_from_material_scientist_env_var(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL_SCI", "some/new-sci-model:latest")
    tiers = picoclaw._load_openclaw_tiers()
    assert tiers["B"]["model"] == "some/new-sci-model:latest"
    assert tiers["C"]["model"] == "some/new-sci-model:latest"


def test_changing_env_var_changes_the_tier_without_touching_yaml(monkeypatch):
    """The exact acceptance criterion: swap a model by editing ONE place (the env var), and the
    escalation ladder picks it up automatically -- no yaml edit required.
    """
    monkeypatch.setenv("OLLAMA_MODEL_DEV", "model-one")
    tiers_before = picoclaw._load_openclaw_tiers()
    assert tiers_before["A"]["model"] == "model-one"

    monkeypatch.setenv("OLLAMA_MODEL_DEV", "model-two")
    tiers_after = picoclaw._load_openclaw_tiers()
    assert tiers_after["A"]["model"] == "model-two"


def test_tier_model_falls_back_to_default_model_when_env_unset(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL_DEV", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL_SCI", raising=False)
    tiers = picoclaw._load_openclaw_tiers()
    assert tiers["A"]["model"] == picoclaw.DEFAULT_MODEL
    assert tiers["B"]["model"] == picoclaw.DEFAULT_MODEL


def test_tier_model_overrides_survive_missing_yaml_file(monkeypatch, tmp_path):
    monkeypatch.setattr(picoclaw, "AGENT_DIR", str(tmp_path))  # no openclaw.config.yaml here
    monkeypatch.setenv("OLLAMA_MODEL_DEV", "fallback-dev-model")
    tiers = picoclaw._load_openclaw_tiers()
    assert tiers["A"]["model"] == "fallback-dev-model"


def test_non_ollama_tiers_are_untouched_by_the_override(monkeypatch):
    tiers = picoclaw._load_openclaw_tiers()
    assert tiers["D"]["provider"] == "openrouter"
    assert tiers["E"]["provider"] == "anthropic"
