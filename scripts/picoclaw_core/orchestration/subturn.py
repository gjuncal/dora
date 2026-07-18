from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol


@dataclass(frozen=True)
class SubTurnRequest:
    role: str
    persona: str
    prompt: str
    context: str = ""
    model_profile: str = ""
    token_budget: int = 1000


@dataclass(frozen=True)
class SubTurnResult:
    text: str
    success: bool
    model: str = ""
    tokens_estimated: int = 0
    error: str = ""


class SubTurnLLM(Protocol):
    def __call__(self, messages: list[dict[str, str]], request: SubTurnRequest) -> SubTurnResult | str:
        ...


def estimate_text_tokens(text: str) -> int:
    return max(1, len(str(text).split())) if str(text).strip() else 0


def build_subturn_messages(request: SubTurnRequest) -> list[dict[str, str]]:
    system_parts = [
        f"You are the {request.persona} sub-agent.",
        f"Role: {request.role}.",
        "Do not call tools, request approvals, write files, run shell commands, or apply patches.",
        "Return only text for the supervisor to review.",
    ]
    if request.model_profile:
        system_parts.append(f"Model profile: {request.model_profile}.")
    if request.token_budget > 0:
        system_parts.append(f"Token budget: {request.token_budget}.")

    user_parts = []
    if request.context.strip():
        user_parts.append(f"Context:\n{request.context.strip()}")
    user_parts.append(f"Task:\n{request.prompt.strip()}")

    return [
        {"role": "system", "content": "\n".join(system_parts)},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


def run_subturn(request: SubTurnRequest, llm: SubTurnLLM) -> SubTurnResult:
    if not request.prompt.strip():
        return SubTurnResult(text="", success=False, error="empty_prompt")
    if request.token_budget <= 0:
        return SubTurnResult(text="", success=False, error="invalid_token_budget")

    try:
        output = llm(build_subturn_messages(request), request)
    except Exception as exc:
        return SubTurnResult(text="", success=False, error=str(exc))

    if isinstance(output, SubTurnResult):
        if output.tokens_estimated:
            return output
        return SubTurnResult(
            text=output.text,
            success=output.success,
            model=output.model,
            tokens_estimated=estimate_text_tokens(output.text),
            error=output.error,
        )

    text = str(output).strip()
    return SubTurnResult(text=text, success=bool(text), tokens_estimated=estimate_text_tokens(text))
