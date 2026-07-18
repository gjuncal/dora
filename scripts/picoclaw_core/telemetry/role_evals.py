"""
WP-30: role-behavior eval harness.

Unlike evals.py's predict_offline() (a deterministic keyword heuristic, no LLM involved), this
module actually drives the real chat() pipeline -- one real Ollama call per case, via a
subprocess invocation of picoclaw.py's own `chat` CLI subcommand with the target model
temporarily substituted in via the role's env var. This is what lets a specific candidate model
be evaluated against concrete behavioral assertions per role (does a conceptual question really
skip tool calls; does a tool-dependent task actually call one; does a broken-tool scenario recover
with a real answer instead of looping) -- exactly the three failure modes found in manual testing
this session (see plan section 0.4 and WP-29).

Deliberately slow (real model calls): meant to run on demand (`evalclaw role-behavior`), never as
part of `npm run sanity`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .evals import load_eval_cases

ROLE_ENV_VARS = {
    "matue": "OLLAMA_MODEL_MATUE",
    "developer": "OLLAMA_MODEL_DEV",
    "material-scientist": "OLLAMA_MODEL_SCI",
    "project-manager": "OLLAMA_MODEL_PM",
}


def load_role_eval_cases(path: str | Path) -> list[dict[str, Any]]:
    return load_eval_cases(path)


def _default_runner(
    python_exe: str, picoclaw_script: str, message: str, role: str, env: dict[str, str], timeout: int,
) -> dict[str, Any]:
    args = [python_exe, picoclaw_script, "chat", "--message", message, "--role", role, "--no-history"]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"error": f"chat call timed out after {timeout}s"}
    if result.returncode != 0:
        return {"error": (result.stderr or "").strip() or "chat subprocess failed"}
    lines = [line for line in result.stdout.strip().splitlines() if line.strip()]
    if not lines:
        return {"error": "chat subprocess produced no output"}
    try:
        return json.loads(lines[-1])
    except Exception:
        return {"error": f"could not parse chat output: {lines[-1][:300]!r}"}


def evaluate_role_case(case: dict[str, Any], chat_output: dict[str, Any]) -> dict[str, Any]:
    case_id = str(case.get("id") or "unnamed")
    if "error" in chat_output:
        return {
            "id": case_id, "passed": False,
            "failures": [f"chat call failed: {chat_output['error']}"],
            "response_preview": "", "tool_calls_used": None, "loop_limit_reached": None,
            "iterations": None, "model": None,
        }

    response = str(chat_output.get("response", ""))
    tool_calls_used = bool(chat_output.get("tool_calls_used", False))
    loop_limit_reached = bool(chat_output.get("loop_limit_reached", False))
    failures: list[str] = []

    if "expect_tool_calls" in case and tool_calls_used != bool(case["expect_tool_calls"]):
        failures.append(f"expect_tool_calls={case['expect_tool_calls']!r}, got {tool_calls_used!r}")
    if case.get("expect_no_loop_limit") and loop_limit_reached:
        failures.append("loop_limit_reached=True, expected the loop to resolve before the limit")
    if not response.strip():
        failures.append("empty response")
    contains_any = case.get("expect_contains_any")
    if contains_any:
        lowered = response.lower()
        if not any(str(term).lower() in lowered for term in contains_any):
            failures.append(f"response did not contain any of {contains_any!r}: {response[:200]!r}")

    return {
        "id": case_id,
        "passed": not failures,
        "failures": failures,
        "response_preview": response[:200],
        "tool_calls_used": tool_calls_used,
        "loop_limit_reached": loop_limit_reached,
        "iterations": chat_output.get("iterations"),
        "model": chat_output.get("model"),
    }


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, int(len(sorted_values) * pct))
    return round(sorted_values[idx], 1)


def run_role_eval_suite(
    cases: list[dict[str, Any]],
    models: list[str],
    *,
    base_env: dict[str, str] | None = None,
    python_exe: str = sys.executable,
    picoclaw_script: str = "",
    timeout: int = 90,
    runner: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    runner = runner or _default_runner
    base_env = dict(base_env or {})
    per_model: dict[str, Any] = {}

    for model in models:
        model_results = []
        latencies: list[float] = []
        for case in cases:
            role = str(case.get("role", ""))
            env_var = ROLE_ENV_VARS.get(role)
            env = dict(base_env)
            if env_var:
                env[env_var] = model
            started = time.time()
            output = runner(python_exe, picoclaw_script, str(case.get("message", "")), role, env, timeout)
            latency_ms = (time.time() - started) * 1000
            latencies.append(latency_ms)
            result = evaluate_role_case(case, output)
            result["latency_ms"] = round(latency_ms, 1)
            model_results.append(result)

        passed = sum(1 for r in model_results if r["passed"])
        total = len(model_results)
        sorted_latencies = sorted(latencies)
        per_model[model] = {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": (passed / total) if total else 0.0,
            "latency_p50_ms": _percentile(sorted_latencies, 0.50),
            "latency_p95_ms": _percentile(sorted_latencies, 0.95),
            "loop_limit_reached_count": sum(1 for r in model_results if r.get("loop_limit_reached")),
            "results": model_results,
        }

    return {"models": per_model}


def role_eval_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Role Behavior Eval",
        "",
        "Real `chat()` calls per (role, model) pair -- not the offline keyword heuristic used by "
        "`evalclaw run`/`evalclaw baseline`.",
        "",
    ]
    for model, data in summary.get("models", {}).items():
        lines.append(f"## {model}")
        lines.append("")
        lines.append(f"- Passed: {data['passed']}/{data['total']} ({data['pass_rate']:.0%})")
        lines.append(f"- Latency p50/p95: {data['latency_p50_ms']}ms / {data['latency_p95_ms']}ms")
        lines.append(f"- loop_limit_reached count: {data['loop_limit_reached_count']}")
        lines.append("")
        lines.append("| Case | Result | Failures |")
        lines.append("| --- | --- | --- |")
        for r in data["results"]:
            status = "PASS" if r["passed"] else "FAIL"
            failures = "; ".join(r.get("failures", [])) or "-"
            lines.append(f"| `{r['id']}` | {status} | {failures} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_role_eval_report(summary: dict[str, Any], output_path: str | Path) -> dict[str, Any]:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(role_eval_markdown(summary), encoding="utf-8")
    return {"written": True, "path": str(path), "size_bytes": path.stat().st_size}
