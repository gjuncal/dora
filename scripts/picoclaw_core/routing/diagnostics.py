from __future__ import annotations


def max_route_diagnostic(
    *,
    role: str,
    complexity_score: int,
    provider_order: list[str] | None,
    max_provider: str | None,
    model_profile: str | None,
    provider_models: dict[str, str],
) -> dict:
    if provider_order == []:
        return {
            "role": role,
            "agent": role,
            "complexity_score": int(complexity_score),
            "tier": "MAX",
            "model": "",
            "provider": "cloud",
            "model_profile": model_profile or "",
            "provider_order": [],
            "reason": f"Unknown or unsupported model profile: {model_profile}",
            "error": "unknown_model_profile",
        }

    order = list(provider_order or [])
    if max_provider:
        selected = str(max_provider).strip().lower()
        if selected in provider_models:
            order = [selected] + [p for p in order if p != selected]
    selected_provider = order[0] if order else "cloud"
    return {
        "role": role,
        "agent": role,
        "complexity_score": int(complexity_score),
        "tier": "MAX",
        "model": provider_models.get(selected_provider, ""),
        "provider": selected_provider,
        "model_profile": model_profile or "",
        "provider_order": order,
        "reason": "MAX mode route only; no provider call performed",
    }


def local_route_diagnostic(
    *,
    role: str,
    complexity_score: int,
    tier: str,
    model: str,
    provider: str,
    model_profile: str = "local_safe",
) -> dict:
    return {
        "role": role,
        "agent": role,
        "complexity_score": int(complexity_score),
        "tier": tier,
        "model": model,
        "provider": provider,
        "model_profile": model_profile,
        "reason": "Local route selected by complexity score and OpenClaw tier config; no LLM call performed",
    }
