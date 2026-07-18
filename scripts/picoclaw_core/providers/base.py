from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ProviderCapabilities:
    supports_streaming: bool = False
    supports_tools: bool = False
    supports_json_mode: bool = False
    supports_vision: bool = False
    supports_audio: bool = False
    supports_video: bool = False
    supports_context_caching: bool = False
    max_context_tokens: int = 0
    max_output_tokens: int = 0
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0
    cache_hit_cost_per_million: float = 0.0
    rate_limit_state: str = "unknown"
    auth_state: str = "unknown"


@dataclass(frozen=True)
class ProviderRequest:
    messages: list[dict]
    model: str
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderResponse:
    provider: str
    model: str
    text: str = ""
    success: bool = True
    failure_code: str = ""
    failure_reason: str = ""
    latency_ms: int = 0
    raw: dict | None = None


@dataclass(frozen=True)
class ProviderAttempt:
    provider: str
    model: str
    success: bool
    latency_ms: int = 0
    failure_code: str = ""
    failure_reason: str = ""
    attempt_index: int = 0


class LLMProvider(Protocol):
    name: str
    capabilities: ProviderCapabilities

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        ...

