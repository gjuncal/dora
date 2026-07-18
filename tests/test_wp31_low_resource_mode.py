"""Tests for WP-31: low-resource mode -- a manual, persistent toggle (marker file, not a
per-turn steering signal) that substitutes a small model for every role's normal one while a
local simulation is eating GPU/RAM. Cloud is never auto-routed to; this only ever swaps one
local model for another.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picoclaw  # type: ignore  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_low_resource_state(monkeypatch, tmp_path):
    monkeypatch.setattr(picoclaw, "AGENT_DIR", str(tmp_path))


def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["picoclaw", *argv])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    return exc_info.value.code, json.loads(capsys.readouterr().out)


# ── is_low_resource_mode / set_low_resource_mode ─────────────────────────────

def test_low_resource_mode_defaults_to_off():
    assert picoclaw.is_low_resource_mode() is False


def test_set_low_resource_mode_on_then_off():
    picoclaw.set_low_resource_mode(True)
    assert picoclaw.is_low_resource_mode() is True

    picoclaw.set_low_resource_mode(False)
    assert picoclaw.is_low_resource_mode() is False


def test_low_resource_mode_persists_across_reads():
    picoclaw.set_low_resource_mode(True)
    assert picoclaw.is_low_resource_mode() is True
    assert picoclaw.is_low_resource_mode() is True  # reading again doesn't reset it


def test_low_resource_mode_survives_a_fresh_module_state_read(tmp_path, monkeypatch):
    # Simulates two separate picoclaw CLI invocations (real usage: one process per chat message)
    # sharing the same marker file on disk.
    monkeypatch.setattr(picoclaw, "AGENT_DIR", str(tmp_path))
    picoclaw.set_low_resource_mode(True)

    # A second "process" reading the same file (no shared Python state, just the file on disk).
    assert picoclaw.is_low_resource_mode() is True


# ── get_role_model ────────────────────────────────────────────────────────────

def test_get_role_model_returns_normal_model_when_mode_is_off(monkeypatch):
    monkeypatch.setitem(picoclaw.ROLE_MODELS, "developer", "normal-dev-model")
    assert picoclaw.get_role_model("developer") == "normal-dev-model"


def test_get_role_model_returns_small_model_for_every_role_when_mode_is_on(monkeypatch):
    monkeypatch.setattr(picoclaw, "LOW_RESOURCE_MODEL", "gemma4:e2b")
    picoclaw.set_low_resource_mode(True)
    for role in ("matue", "developer", "material-scientist", "project-manager"):
        assert picoclaw.get_role_model(role) == "gemma4:e2b"


def test_get_role_model_restores_normal_models_after_turning_off(monkeypatch):
    monkeypatch.setitem(picoclaw.ROLE_MODELS, "developer", "normal-dev-model")
    picoclaw.set_low_resource_mode(True)
    assert picoclaw.get_role_model("developer") != "normal-dev-model"

    picoclaw.set_low_resource_mode(False)
    assert picoclaw.get_role_model("developer") == "normal-dev-model"


# ── _choose_initial_local_model: mode overrides the tier ladder too ─────────

def test_choose_initial_local_model_ignores_tier_ladder_when_low_resource(monkeypatch):
    monkeypatch.setattr(picoclaw, "LOW_RESOURCE_MODEL", "gemma4:e2b")
    picoclaw.set_low_resource_mode(True)
    tiers_cfg = {
        "A": {"model": "heavy-model-a", "enabled": True, "provider": "ollama"},
        "B": {"model": "heavy-model-b", "enabled": True, "provider": "ollama"},
        "C": {"model": "heavy-model-c", "enabled": True, "provider": "ollama"},
    }
    # High complexity would normally escalate past tier3 into the A/B/C ladder -- must not here.
    model, tier = picoclaw._choose_initial_local_model("developer", complexity_score=10, tiers_cfg=tiers_cfg)
    assert model == "gemma4:e2b"
    assert tier == "tier3"


def test_choose_initial_local_model_uses_normal_ladder_when_mode_is_off():
    tiers_cfg = {
        "A": {"model": "heavy-model-a", "enabled": True, "provider": "ollama"},
        "B": {"model": "heavy-model-b", "enabled": True, "provider": "ollama"},
        "C": {"model": "heavy-model-c", "enabled": True, "provider": "ollama"},
    }
    model, tier = picoclaw._choose_initial_local_model("developer", complexity_score=10, tiers_cfg=tiers_cfg)
    assert model != "gemma4:e2b"


# ── CLI subcommands ──────────────────────────────────────────────────────────

def test_cli_low_resource_mode_on_off_status(monkeypatch, capsys):
    code, payload = _run(monkeypatch, capsys, ["low-resource-mode", "status"])
    assert code == 0
    assert payload["enabled"] is False

    code, payload = _run(monkeypatch, capsys, ["low-resource-mode", "on"])
    assert code == 0
    assert payload["enabled"] is True

    code, payload = _run(monkeypatch, capsys, ["low-resource-mode", "status"])
    assert code == 0
    assert payload["enabled"] is True

    code, payload = _run(monkeypatch, capsys, ["low-resource-mode", "off"])
    assert code == 0
    assert payload["enabled"] is False


# ── cloud is never auto-routed to ────────────────────────────────────────────

def test_low_resource_mode_never_enables_max_mode():
    """Structural guard: turning the mode on/off must never touch max_mode/steering state --
    it only ever substitutes a local model for another local model.
    """
    picoclaw.reset_steering_state()
    picoclaw.set_low_resource_mode(True)
    assert picoclaw.STEERING_STATE["use_max"] is False


# ── _next_local_tier_model: mode blocks intra-turn escalation (WP-33 item 1) ─

def test_next_local_tier_model_stays_put_when_low_resource_mode_is_on():
    picoclaw.set_low_resource_mode(True)
    tiers_cfg = {
        "A": {"model": "heavy-model-a", "enabled": True, "provider": "ollama"},
        "B": {"model": "heavy-model-b", "enabled": True, "provider": "ollama"},
        "C": {"model": "heavy-model-c", "enabled": True, "provider": "ollama"},
    }
    tier, model = picoclaw._next_local_tier_model("tier3", "gemma4:e2b", tiers_cfg)
    assert (tier, model) == ("tier3", "gemma4:e2b")


def test_next_local_tier_model_still_escalates_when_mode_is_off():
    picoclaw.set_low_resource_mode(False)
    tiers_cfg = {
        "A": {"model": "heavy-model-a", "enabled": True, "provider": "ollama"},
        "B": {"model": "heavy-model-b", "enabled": True, "provider": "ollama"},
        "C": {"model": "heavy-model-c", "enabled": True, "provider": "ollama"},
    }
    tier, model = picoclaw._next_local_tier_model("A", "heavy-model-a", tiers_cfg)
    assert (tier, model) == ("B", "heavy-model-b")
    picoclaw.set_low_resource_mode(False)
