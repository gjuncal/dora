from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import (  # type: ignore  # noqa: E402
    ProviderAttempt,
    ProviderCapabilities,
    ProviderRequest,
    ProviderResponse,
)


def test_provider_capabilities_default_to_safe_unknowns():
    caps = ProviderCapabilities()

    assert caps.supports_streaming is False
    assert caps.supports_tools is False
    assert caps.max_context_tokens == 0
    assert caps.input_cost_per_million == 0.0
    assert caps.auth_state == "unknown"


def test_provider_request_and_response_are_structured():
    request = ProviderRequest(
        messages=[{"role": "user", "content": "hello"}],
        model="demo-model",
        stream=True,
        max_tokens=128,
    )
    response = ProviderResponse(provider="demo", model=request.model, text="hi", latency_ms=12)
    attempt = ProviderAttempt(provider=response.provider, model=response.model, success=response.success, latency_ms=12)

    assert request.messages[0]["content"] == "hello"
    assert request.stream is True
    assert response.success is True
    assert response.text == "hi"
    assert attempt.failure_code == ""

