from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import ProviderRequest  # type: ignore  # noqa: E402
from picoclaw_core.providers.openrouter import OpenRouterProvider  # type: ignore  # noqa: E402


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):  # noqa: ANN001
        return False

    def read(self) -> bytes:
        return self._body


def test_openrouter_provider_sets_required_headers_and_parses_response():
    captured = {}

    def fake_open(req, timeout=120):  # noqa: ANN001
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"choices": [{"message": {"content": "olá do openrouter"}}]})

    provider = OpenRouterProvider(
        base_url="https://openrouter.ai/api/v1/chat/completions",
        api_key="openrouter-key",
        model="qwen/qwen3.6-plus:free",
        max_tokens=123,
        opener=fake_open,
    )

    response = provider.complete(
        ProviderRequest(
            messages=[{"role": "user", "content": "oi"}],
            model="qwen/qwen3.6-plus:free",
            temperature=0.5,
        )
    )

    assert response.success is True
    assert response.provider == "openrouter"
    assert response.text == "olá do openrouter"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer openrouter-key"
    assert captured["headers"]["Http-referer"] == "https://toneclaw.local"
    assert captured["headers"]["X-title"] == "ToneClaw"
    assert captured["payload"]["model"] == "qwen/qwen3.6-plus:free"
    assert captured["payload"]["max_tokens"] == 123
    assert captured["payload"]["temperature"] == 0.5
    assert captured["payload"]["stream"] is False
    assert captured["timeout"] == 120


def test_openrouter_provider_fails_closed_without_api_key():
    provider = OpenRouterProvider(
        base_url="https://openrouter.ai/api/v1/chat/completions",
        api_key="",
        model="qwen/qwen3.6-plus:free",
    )

    response = provider.complete(ProviderRequest(messages=[], model="qwen/qwen3.6-plus:free"))

    assert response.success is False
    assert response.provider == "openrouter"
    assert response.failure_code == "no_api_key"
    assert response.failure_reason == "missing_credentials"
