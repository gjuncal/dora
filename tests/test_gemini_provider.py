from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.providers.base import ProviderRequest  # type: ignore  # noqa: E402
from picoclaw_core.providers.gemini import (  # type: ignore  # noqa: E402
    GeminiProvider,
    extract_gemini_text,
    to_gemini_payload,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):  # noqa: ANN001
        return False

    def read(self) -> bytes:
        return self._body


def test_to_gemini_payload_maps_roles_and_preserves_extra_system_notes():
    payload = to_gemini_payload(
        [
            {"role": "system", "content": "base instruction"},
            {"role": "system", "content": "extra instruction"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ],
        max_output_tokens=77,
        temperature=0.25,
    )

    assert payload["systemInstruction"]["parts"][0]["text"] == "base instruction"
    assert payload["generationConfig"]["maxOutputTokens"] == 77
    assert payload["generationConfig"]["temperature"] == 0.25
    assert payload["contents"][0]["role"] == "user"
    assert payload["contents"][0]["parts"][0]["text"] == "[System note]\nextra instruction"
    assert payload["contents"][1]["role"] == "user"
    assert payload["contents"][2]["role"] == "model"


def test_extract_gemini_text_concatenates_candidate_parts():
    assert (
        extract_gemini_text(
            {
                "candidates": [
                    {"content": {"parts": [{"text": "hello "}, {"text": "there"}]}},
                    {"content": {"parts": [{"text": "!"}]}},
                ]
            }
        )
        == "hello there!"
    )


def test_gemini_provider_builds_request_and_parses_response():
    captured = {}

    def fake_open(req, timeout=120):  # noqa: ANN001
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": "gemini ok"}]}}]})

    provider = GeminiProvider(
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="google-key",
        model="gemini-2.5-flash",
        max_output_tokens=256,
        opener=fake_open,
    )

    response = provider.complete(
        ProviderRequest(
            messages=[{"role": "user", "content": "oi"}],
            model="gemini-2.5-flash",
            temperature=0.5,
            max_tokens=64,
        )
    )

    assert response.success is True
    assert response.provider == "gemini"
    assert response.text == "gemini ok"
    assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert captured["headers"]["X-goog-api-key"] == "google-key"
    assert captured["payload"]["generationConfig"]["maxOutputTokens"] == 64
    assert captured["timeout"] == 120


def test_gemini_provider_fails_closed_without_api_key():
    provider = GeminiProvider(
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="",
        model="gemini-2.5-flash",
    )

    response = provider.complete(ProviderRequest(messages=[], model="gemini-2.5-flash"))

    assert response.success is False
    assert response.provider == "gemini"
    assert response.failure_code == "no_api_key"
    assert response.failure_reason == "missing_credentials"
