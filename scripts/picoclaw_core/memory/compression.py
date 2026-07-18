from __future__ import annotations

import re
from typing import Any


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[a-zA-Z0-9]{2,}", str(text).lower()))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(text)) if s.strip()]


def _select_query_aware_text(query: str, chunk: str, max_chars: int) -> tuple[str, bool]:
    if len(chunk) <= max_chars:
        return chunk, False

    query_terms = _terms(query)
    selected: list[str] = []
    for sentence in _sentences(chunk):
        if _terms(sentence) & query_terms:
            selected.append(sentence)
        if len(" ".join(selected)) >= max_chars:
            break

    if not selected:
        selected = [chunk[:max_chars]]

    text = " ".join(selected)
    truncated = len(text) > max_chars or len(text) < len(chunk)
    if len(text) > max_chars:
        text = text[:max_chars].rstrip()
    if truncated:
        text = f"{text} ... [truncated]"
    return text, truncated


def compress_context(query: str, chunks: list[dict[str, Any]], max_chars: int = 4000) -> dict[str, Any]:
    budget = max(200, int(max_chars))
    out_chunks: list[dict[str, Any]] = []
    used = 0
    any_truncated = False

    for chunk in chunks:
        raw_text = str(chunk.get("chunk") or chunk.get("text") or "")
        remaining = max(120, budget - used)
        text, truncated = _select_query_aware_text(query, raw_text, remaining)
        item = {
            "source": chunk.get("source", "unknown"),
            "chunk_id": chunk.get("chunk_id"),
            "doc_id": chunk.get("doc_id"),
            "score": chunk.get("score", 0.0),
            "chunk": text,
        }
        out_chunks.append(item)
        used += len(text)
        any_truncated = any_truncated or truncated
        if used >= budget:
            any_truncated = True
            break

    return {
        "query": query,
        "chunks": out_chunks,
        "truncated": any_truncated or len(out_chunks) < len(chunks),
    }
