from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from .base import ProviderCapabilities, ProviderRequest, ProviderResponse


UrlOpener = Callable[..., object]


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        max_tokens: int = 4096,
        headers: dict[str, str] | None = None,
        opener: UrlOpener | None = None,
    ) -> None:
        self.name = name
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.max_tokens = int(max_tokens)
        self.extra_headers = headers or {}
        self._opener = opener or urllib.request.urlopen
        self.capabilities = ProviderCapabilities(
            supports_streaming=True,
            supports_tools=False,
            max_output_tokens=self.max_tokens,
            auth_state="configured" if api_key else "missing",
        )

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            **self.extra_headers,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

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

        payload = {
            "model": model,
            "messages": request.messages,
            "stream": bool(request.stream),
            "max_tokens": int(request.max_tokens or self.max_tokens),
        }
        if request.temperature is not None:
            payload["temperature"] = float(request.temperature)

        req = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        try:
            with self._opener(req, timeout=120) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = (
                raw.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
            )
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

