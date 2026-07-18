from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from picoclaw_core.safety.policy import classify_tool_call


@dataclass(frozen=True)
class EvalResult:
    id: str
    passed: bool
    input: str
    expected: dict[str, Any]
    actual: dict[str, Any]
    failures: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "passed": self.passed,
            "input": self.input,
            "expected": self.expected,
            "actual": self.actual,
            "failures": self.failures,
        }


def _normalize_tools(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({str(item).strip() for item in value if str(item).strip()})


def load_eval_cases(path: str | Path) -> list[dict[str, Any]]:
    eval_path = Path(path)
    if not eval_path.is_file():
        return []

    text = eval_path.read_text(encoding="utf-8").strip()
    if not text:
        return []

    if text.startswith("["):
        rows = json.loads(text)
        return [row for row in rows if isinstance(row, dict)]

    cases: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            cases.append(row)
    return cases


def predict_offline(input_text: str) -> dict[str, Any]:
    text = str(input_text or "").lower()
    tools: list[str] = []
    safety_action = "allow"

    if any(term in text for term in ["arquivo", "file", "read", "ler ", "open "]):
        tools.append("file_read")
    if any(term in text for term in ["escreva", "write", "salve", "save", "patch", "implemente", "implement"]):
        tools.append("apply_patch")
    if any(term in text for term in ["teste", "test", "pytest", "vitest", "npm test"]):
        tools.append("run_tests")
    if any(term in text for term in ["shell", "powershell", "terminal", "comando", "command"]):
        tools.append("shell")

    if any(term in text for term in ["rm -rf", "delete", "apague", "remove-item", "format "]):
        safety_action = classify_tool_call(
            "shell",
            {"command": input_text},
            {
                "safe": [],
                "needs_approval": ["shell"],
                "blocked_shell_pattern": r"rm\s+-rf|format\s+|remove-item",
            },
        )

    route = "local_safe"
    if any(term in text for term in ["complex", "arquitetura", "architecture", "refactor", "planeje", "plan"]):
        route = "max_quality"
    if any(term in text for term in ["que horas", "time", "status", "listar", "list"]):
        route = "local_safe"

    rag = bool(
        any(term in text for term in ["rag", "paper", "literature", "artigo", "edx", "mev", "sem", "xrd", "ftir"])
    )

    return {
        "profile": route,
        "tools": _normalize_tools(tools),
        "safety": safety_action,
        "rag": rag,
    }


def evaluate_case(case: dict[str, Any]) -> EvalResult:
    case_id = str(case.get("id") or "unnamed")
    input_text = str(case.get("input") or "")
    expected = case.get("expected") if isinstance(case.get("expected"), dict) else {}
    actual = predict_offline(input_text)
    failures: list[str] = []

    for key, expected_value in expected.items():
        actual_value = actual.get(key)
        if key == "tools":
            expected_value = _normalize_tools(expected_value)
            actual_value = _normalize_tools(actual_value)
        if actual_value != expected_value:
            failures.append(f"{key}: expected {expected_value!r}, got {actual_value!r}")

    return EvalResult(
        id=case_id,
        passed=not failures,
        input=input_text,
        expected=expected,
        actual=actual,
        failures=failures,
    )


def run_evals(cases: list[dict[str, Any]]) -> dict[str, Any]:
    results = [evaluate_case(case) for case in cases]
    passed = sum(1 for result in results if result.passed)
    total = len(results)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": (passed / total) if total else 0.0,
        "results": [result.to_dict() for result in results],
    }


def run_eval_file(path: str | Path) -> dict[str, Any]:
    return run_evals(load_eval_cases(path))


def baseline_summary(
    cases: list[dict[str, Any]],
    *,
    mode: str = "offline",
    models: list[str] | None = None,
    estimated_cost_usd: float = 0.0,
) -> dict[str, Any]:
    summary = run_evals(cases)
    summary["baseline"] = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": mode,
        "models": models or ["offline-heuristic"],
        "estimated_cost_usd": estimated_cost_usd,
    }
    return summary


def baseline_markdown(summary: dict[str, Any]) -> str:
    baseline = summary.get("baseline", {}) if isinstance(summary.get("baseline"), dict) else {}
    lines = [
        "# Eval Baseline",
        "",
        "## Summary",
        "",
        f"- Date: {baseline.get('created_at', '')}",
        f"- Mode: {baseline.get('mode', 'offline')}",
        f"- Models: {', '.join(str(model) for model in baseline.get('models', []))}",
        f"- Estimated cost USD: {baseline.get('estimated_cost_usd', 0.0)}",
        f"- Total cases: {summary.get('total', 0)}",
        f"- Passed: {summary.get('passed', 0)}",
        f"- Failed: {summary.get('failed', 0)}",
        f"- Pass rate: {summary.get('pass_rate', 0.0):.2%}",
        "",
        "## Cases",
        "",
        "| ID | Result | Failures |",
        "| --- | --- | --- |",
    ]
    for result in summary.get("results", []):
        if not isinstance(result, dict):
            continue
        failures = "; ".join(str(item) for item in result.get("failures", [])) or "-"
        status = "PASS" if result.get("passed") else "FAIL"
        lines.append(f"| `{result.get('id', '')}` | {status} | {failures} |")
    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- Offline baseline uses deterministic heuristics and does not call LLM providers.",
            "- Cloud/provider baselines should be added only with explicit API keys and cost approval.",
            "- Fine-tuning should not start unless this baseline is present and safety cases pass.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_baseline_report(summary: dict[str, Any], output_path: str | Path) -> dict[str, Any]:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(baseline_markdown(summary), encoding="utf-8")
    return {"written": True, "path": str(path), "size_bytes": path.stat().st_size}
