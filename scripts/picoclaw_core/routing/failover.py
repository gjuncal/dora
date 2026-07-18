from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable


Clock = Callable[[], float]


@dataclass
class ProviderFailureState:
    failure_count: int = 0
    last_failure_at: float = 0.0
    cooldown_until: float = 0.0


class ProviderCooldowns:
    def __init__(
        self,
        *,
        threshold: int = 2,
        cooldown_seconds: float = 60.0,
        clock: Clock | None = None,
    ) -> None:
        self.threshold = max(1, int(threshold))
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self.clock = clock or time.time
        self._states: dict[str, ProviderFailureState] = {}

    def state(self, provider: str) -> ProviderFailureState:
        key = provider.strip().lower()
        if key not in self._states:
            self._states[key] = ProviderFailureState()
        return self._states[key]

    def is_blocked(self, provider: str) -> bool:
        return self.state(provider).cooldown_until > self.clock()

    def remaining_seconds(self, provider: str) -> int:
        return max(0, int(round(self.state(provider).cooldown_until - self.clock())))

    def record_success(self, provider: str) -> None:
        self._states[provider.strip().lower()] = ProviderFailureState()

    def record_failure(self, provider: str, *, retriable: bool = True) -> ProviderFailureState:
        state = self.state(provider)
        now = self.clock()
        state.failure_count += 1
        state.last_failure_at = now
        if retriable and state.failure_count >= self.threshold:
            state.cooldown_until = now + self.cooldown_seconds
        return state
