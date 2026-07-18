from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pytest

from picoclaw_core.providers.base import ProviderCapabilities  # type: ignore  # noqa: E402
from picoclaw_core.providers.registry import ProviderRegistry, StaticProvider  # type: ignore  # noqa: E402


def test_provider_registry_registers_and_lists_metadata():
    registry = ProviderRegistry()
    registry.register(
        StaticProvider(
            "Ollama",
            ProviderCapabilities(supports_streaming=True, supports_tools=True, max_context_tokens=128000),
        )
    )

    assert registry.names() == ["ollama"]
    assert registry.get("OLLAMA") is not None
    listed = registry.list()
    assert listed[0]["name"] == "Ollama"
    assert listed[0]["capabilities"]["supports_streaming"] is True
    assert listed[0]["capabilities"]["max_context_tokens"] == 128000


def test_provider_registry_rejects_blank_names_and_requires_known_provider():
    registry = ProviderRegistry()

    with pytest.raises(ValueError):
        registry.register(StaticProvider(""))

    with pytest.raises(KeyError):
        registry.require("missing")

