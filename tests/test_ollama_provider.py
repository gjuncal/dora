from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import ProviderRequest  # type: ignore  # noqa: E402
from picoclaw_core.providers.ollama import OllamaProvider  # type: ignore  # noqa: E402


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):  # noqa: ANN001
        return False

    def read(self) -> bytes:
        return self._body


def test_ollama_provider_builds_chat_request_and_parses_response():
    captured = {}

    def fake_open(req, timeout=120):  # noqa: ANN001
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"message": {"content": "local ok"}})

    provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="gemma4:e4b",
        opener=fake_open,
    )

    response = provider.complete(
        ProviderRequest(
            messages=[{"role": "user", "content": "oi"}],
            model="gemma4:e4b",
            temperature=0.2,
            max_tokens=128,
            metadata={"tools": [{"type": "function", "function": {"name": "status"}}]},
        )
    )

    assert response.success is True
    assert response.provider == "ollama"
    assert response.text == "local ok"
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert captured["headers"]["Content-type"] == "application/json"
    assert captured["payload"]["model"] == "gemma4:e4b"
    assert captured["payload"]["messages"][0]["content"] == "oi"
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["options"]["temperature"] == 0.2
    assert captured["payload"]["options"]["num_predict"] == 128
    assert captured["payload"]["tools"][0]["function"]["name"] == "status"
    assert captured["timeout"] == 120


def test_ollama_provider_reports_local_capabilities():
    provider = OllamaProvider(base_url="http://localhost:11434", model="gemma4:e4b")

    assert provider.capabilities.supports_streaming is True
    assert provider.capabilities.supports_tools is True
    assert provider.capabilities.auth_state == "local"
    assert provider.capabilities.input_cost_per_million == 0.0
