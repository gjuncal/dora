from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from .base import ProviderCapabilities, ProviderRequest, ProviderResponse


UrlOpener = Callable[..., object]


class OllamaProvider:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        max_context_tokens: int = 128000,
        opener: UrlOpener | None = None,
    ) -> None:
        self.name = "ollama"
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._opener = opener or urllib.request.urlopen
        self.capabilities = ProviderCapabilities(
            supports_streaming=True,
            supports_tools=True,
            max_context_tokens=int(max_context_tokens),
            input_cost_per_million=0.0,
            output_cost_per_million=0.0,
            auth_state="local",
        )

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        started = time.time()
        model = request.model or self.model
        payload: dict = {
            "model": model,
            "messages": request.messages,
            "stream": bool(request.stream),
            "options": {
                "temperature": request.temperature if request.temperature is not None else 0.4,
                "num_predict": int(request.max_tokens or 2048),
                "top_p": 0.9,
                "repeat_penalty": 1.15,
            },
        }
        tools = request.metadata.get("tools") if isinstance(request.metadata, dict) else None
        if tools:
            payload["tools"] = tools

        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener(req, timeout=120) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            message = raw.get("message", {})
            if not isinstance(message, dict):
                message = {}
            text = message.get("content", "")
            return ProviderResponse(
                provider=self.name,
                model=model,
                text=str(text or ""),
                success=True,
                latency_ms=int((time.time() - started) * 1000),
                raw=raw,
            )
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                body = ""
            try:
                reason = json.loads(body).get("error", body)
            except Exception:
                reason = body or str(exc)
            return ProviderResponse(
                provider=self.name,
                model=model,
                success=False,
                failure_code=f"http_{exc.code}",
                failure_reason=str(reason),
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
