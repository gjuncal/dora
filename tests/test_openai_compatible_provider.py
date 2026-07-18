from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import ProviderRequest  # type: ignore  # noqa: E402
from picoclaw_core.providers.openai_compatible import OpenAICompatibleProvider  # type: ignore  # noqa: E402


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):  # noqa: ANN001
        return False

    def read(self) -> bytes:
        return self._body


def test_openai_compatible_provider_builds_payload_and_parses_response():
    captured = {}

    def fake_open(req, timeout=120):  # noqa: ANN001
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["timeout"] = timeout
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse({"choices": [{"message": {"content": "hello back"}}]})

    provider = OpenAICompatibleProvider(
        name="demo",
        base_url="https://example.test/v1/chat/completions",
        api_key="test-key",
        model="demo-model",
        opener=fake_open,
    )
    response = provider.complete(
        ProviderRequest(messages=[{"role": "user", "content": "hi"}], model="demo-model", max_tokens=64)
    )

    assert response.success is True
    assert response.text == "hello back"
    assert captured["payload"]["model"] == "demo-model"
    assert captured["payload"]["messages"][0]["content"] == "hi"
    assert captured["payload"]["max_tokens"] == 64
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_openai_compatible_provider_fails_closed_without_api_key():
    provider = OpenAICompatibleProvider(
        name="demo",
        base_url="https://example.test/v1/chat/completions",
        api_key="",
        model="demo-model",
    )

    response = provider.complete(ProviderRequest(messages=[], model="demo-model"))

    assert response.success is False
    assert response.failure_code == "no_api_key"
    assert response.failure_reason == "missing_credentials"
