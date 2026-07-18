from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from .base import ProviderCapabilities, ProviderRequest, ProviderResponse


UrlOpener = Callable[..., object]


def extract_gemini_text(response: dict) -> str:
    tokens: list[str] = []
    candidates = response.get("candidates", [])
    if not isinstance(candidates, list):
        return ""
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content", {})
        if not isinstance(content, dict):
            continue
        parts = content.get("parts", [])
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            text = part.get("text")
            if isinstance(text, str) and text:
                tokens.append(text)
    return "".join(tokens)


def to_gemini_payload(
    messages: list[dict],
    *,
    max_output_tokens: int,
    temperature: float = 0.5,
) -> dict:
    system_instruction: str | None = None
    contents: list[dict] = []

    for entry in messages:
        role = str(entry.get("role", "")).strip().lower()
        content = str(entry.get("content", "")).strip()
        if not content:
            continue

        if role == "system":
            if system_instruction is None:
                system_instruction = content
            else:
                contents.append({"role": "user", "parts": [{"text": f"[System note]\n{content}"}]})
            continue

        mapped_role = "model" if role == "assistant" else "user"
        contents.append({"role": mapped_role, "parts": [{"text": content}]})

    if not contents:
        contents.append({"role": "user", "parts": [{"text": "Respond with a short acknowledgment."}]})

    payload: dict[str, object] = {
        "contents": contents,
        "generationConfig": {
            "temperature": float(temperature),
            "maxOutputTokens": int(max_output_tokens),
        },
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    return payload


class GeminiProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        max_output_tokens: int = 4096,
        opener: UrlOpener | None = None,
    ) -> None:
        self.name = "gemini"
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.max_output_tokens = int(max_output_tokens)
        self._opener = opener or urllib.request.urlopen
        self.capabilities = ProviderCapabilities(
            supports_streaming=True,
            supports_tools=False,
            max_output_tokens=self.max_output_tokens,
            auth_state="configured" if api_key else "missing",
        )

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        started = time.time()
        model = request.model or self.model
        if not self.api_key:
            return ProviderResponse(
                provider=self.name,
                model=model,
                success=False,
                failure_code="no_api_key",
                failure_reason="missing_credentials",
            )

        endpoint = f"{self.base_url}/models/{model}:generateContent"
        payload = to_gemini_payload(
            request.messages,
            max_output_tokens=request.max_tokens or self.max_output_tokens,
            temperature=request.temperature if request.temperature is not None else 0.5,
        )
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )
        try:
            with self._opener(req, timeout=120) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            return ProviderResponse(
                provider=self.name,
                model=model,
                text=extract_gemini_text(raw),
                success=True,
                latency_ms=int((time.time() - started) * 1000),
                raw=raw,
            )
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                body = ""
            return ProviderResponse(
                provider=self.name,
                model=model,
                success=False,
                failure_code=f"http_{exc.code}",
                failure_reason=body or str(exc),
                latency_ms=int((time.time() - started) * 1000),
            )
        except Exception as exc:
            return ProviderResponse(
                provider=self.name,
                model=model,
                success=False,
                failure_code="request_failed",
                failure_reason=str(exc),
                latency_ms=int((time.time() - started) * 1000),
            )
