from __future__ import annotations

from collections.abc import Callable

from .openai_compatible import OpenAICompatibleProvider


OPENROUTER_REFERER = "https://toneclaw.local"
OPENROUTER_TITLE = "ToneClaw"


class OpenRouterProvider(OpenAICompatibleProvider):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        max_tokens: int = 4096,
        opener: Callable[..., object] | None = None,
    ) -> None:
        super().__init__(
            name="openrouter",
            base_url=base_url,
            api_key=api_key,
            model=model,
            max_tokens=max_tokens,
            headers={
                "HTTP-Referer": OPENROUTER_REFERER,
                "X-Title": OPENROUTER_TITLE,
            },
            opener=opener,
        )
