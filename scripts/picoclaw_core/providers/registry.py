from __future__ import annotations

from dataclasses import asdict

from .base import LLMProvider, ProviderCapabilities


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, LLMProvider] = {}

    def register(self, provider: LLMProvider) -> None:
        name = provider.name.strip().lower()
        if not name:
            raise ValueError("Provider name is required")
        self._providers[name] = provider

    def get(self, name: str) -> LLMProvider | None:
        return self._providers.get(name.strip().lower())

    def require(self, name: str) -> LLMProvider:
        provider = self.get(name)
        if provider is None:
            raise KeyError(f"Unknown provider: {name}")
        return provider

    def names(self) -> list[str]:
        return sorted(self._providers)

    def list(self) -> list[dict]:
        out = []
        for name in self.names():
            provider = self._providers[name]
            out.append(
                {
                    "name": provider.name,
                    "capabilities": asdict(provider.capabilities),
                }
            )
        return out


class StaticProvider:
    def __init__(self, name: str, capabilities: ProviderCapabilities | None = None) -> None:
        self.name = name
        self.capabilities = capabilities or ProviderCapabilities()

    def complete(self, request):  # noqa: ANN001
        raise NotImplementedError("StaticProvider is metadata-only")

