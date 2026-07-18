from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ModelProfile:
    name: str
    primary: str
    fallbacks: list[str] = field(default_factory=list)
    max_cost_usd: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def _scalar(raw: str) -> object:
    value = raw.strip()
    if value in ("[]", ""):
        return []
    if value[0:1] in ("'", '"') and value[-1:] == value[0]:
        value = value[1:-1]
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _parse_profiles_yaml(text: str) -> dict[str, ModelProfile]:
    profiles: dict[str, dict] = {}
    in_profiles = False
    current: str | None = None
    list_key: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        stripped = line.strip()
        if not stripped:
            continue

        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            in_profiles = stripped == "model_profiles:"
            current = None
            list_key = None
            continue
        if not in_profiles:
            continue

        if indent == 2 and stripped.endswith(":"):
            current = stripped[:-1].strip()
            profiles[current] = {}
            list_key = None
            continue
        if current is None:
            continue

        if indent == 4 and ":" in stripped:
            key, raw_value = stripped.split(":", 1)
            key = key.strip()
            value = _scalar(raw_value)
            profiles[current][key] = value
            list_key = key if value == [] else None
            continue

        if indent >= 6 and stripped.startswith("- ") and list_key:
            profiles[current].setdefault(list_key, []).append(str(_scalar(stripped[2:])))

    out: dict[str, ModelProfile] = {}
    for name, raw in profiles.items():
        primary = str(raw.get("primary", "")).strip()
        if not primary:
            raise ValueError(f"Model profile '{name}' must define primary")
        fallbacks_raw = raw.get("fallbacks", [])
        if not isinstance(fallbacks_raw, list):
            raise ValueError(f"Model profile '{name}' fallbacks must be a list")
        out[name] = ModelProfile(
            name=name,
            primary=primary,
            fallbacks=[str(item).strip() for item in fallbacks_raw if str(item).strip()],
            max_cost_usd=float(raw.get("max_cost_usd", 0.0) or 0.0),
        )
    return out


def load_model_profiles(path: str | Path) -> dict[str, ModelProfile]:
    profile_path = Path(path)
    if not profile_path.exists():
        return {}
    return _parse_profiles_yaml(profile_path.read_text(encoding="utf-8"))


def model_profiles_dict(path: str | Path) -> dict[str, dict]:
    return {name: profile.to_dict() for name, profile in load_model_profiles(path).items()}
