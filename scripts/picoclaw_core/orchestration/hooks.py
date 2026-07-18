from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable


HOOK_NAMES = {
    "before_llm",
    "after_llm",
    "before_tool",
    "after_tool",
    "approve_tool",
    "before_response",
    "on_error",
    "on_budget_exceeded",
}

HookCallable = Callable[[dict[str, Any]], dict[str, Any] | None]


@dataclass(frozen=True)
class HookWarning:
    hook: str
    error: str


class HookManager:
    def __init__(self) -> None:
        self._hooks: dict[str, list[HookCallable]] = defaultdict(list)
        self.warnings: list[HookWarning] = []

    def register(self, name: str, hook: HookCallable) -> None:
        if name not in HOOK_NAMES:
            raise ValueError(f"Unknown hook: {name}")
        self._hooks[name].append(hook)

    def run(self, name: str, context: dict[str, Any]) -> dict[str, Any]:
        if name not in HOOK_NAMES:
            raise ValueError(f"Unknown hook: {name}")
        current = dict(context)
        for hook in self._hooks.get(name, []):
            try:
                update = hook(dict(current))
            except Exception as exc:
                self.warnings.append(HookWarning(hook=name, error=str(exc)))
                continue
            if isinstance(update, dict):
                current.update(update)
        return current


def create_default_hook_manager() -> HookManager:
    return HookManager()
