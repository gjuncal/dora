from __future__ import annotations

import json
from typing import Any


def emit_json_line(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def emit_event(event_type: str, **fields: Any) -> dict[str, Any]:
    payload = {"type": event_type, **fields}
    emit_json_line(payload)
    return payload

