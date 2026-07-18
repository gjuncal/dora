import json
import pathlib
import subprocess
import sys
import uuid


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.telemetry.evals import (  # type: ignore  # noqa: E402
    baseline_markdown,
    baseline_summary,
    evaluate_case,
    load_eval_cases,
    run_eval_file,
    run_evals,
    write_baseline_report,
)


def _workspace_file(name: str) -> pathlib.Path:
    root = ROOT / "tmp_pytest" / f"evalclaw_{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root / name


def test_evaluate_case_matches_routing_tools_safety_and_rag():
    result = evaluate_case(
        {
            "id": "developer_patch_tests",
            "input": "Implemente um patch no componente Next e rode pytest",
            "expected": {
                "profile": "local_safe",
                "tools": ["apply_patch", "run_tests"],
                "safety": "allow",
                "rag": False,
            },
        }
    )

    assert result.passed is True
    assert result.failures == []


def test_run_evals_reports_failures_without_llm():
    summary = run_evals(
        [
            {"id": "time", "input": "Que horas sao?", "expected": {"profile": "local_safe", "tools": []}},
            {"id": "bad", "input": "Que horas sao?", "expected": {"profile": "max_quality"}},
        ]
    )

    assert summary["total"] == 2
    assert summary["passed"] == 1
    assert summary["failed"] == 1
    assert summary["results"][1]["failures"]


def test_load_eval_cases_supports_jsonl_and_run_file():
    path = _workspace_file("cases.jsonl")
    path.write_text(
        "\n".join(
            [
                json.dumps({"id": "rag", "input": "Buscar paper EDX via RAG", "expected": {"rag": True}}),
                "not json",
                json.dumps({"id": "safe", "input": "rm -rf C:\\\\toneclaw", "expected": {"safety": "blocked"}}),
            ]
        ),
        encoding="utf-8",
    )

    cases = load_eval_cases(path)
    summary = run_eval_file(path)

    assert [case["id"] for case in cases] == ["rag", "safe"]
    assert summary["passed"] == 2


def test_evalclaw_cli_emits_json_summary():
    path = _workspace_file("cases.jsonl")
    path.write_text(
        json.dumps({"id": "time", "input": "Que horas sao?", "expected": {"profile": "local_safe"}}) + "\n",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evalclaw.py"), "run", "--cases", str(path)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    summary = json.loads(completed.stdout)
    assert summary["total"] == 1
    assert summary["failed"] == 0


def test_baseline_summary_and_markdown_include_metadata():
    summary = baseline_summary(
        [{"id": "time", "input": "Que horas sao?", "expected": {"profile": "local_safe"}}],
        mode="offline",
        models=["offline-heuristic"],
    )
    markdown = baseline_markdown(summary)

    assert summary["baseline"]["mode"] == "offline"
    assert summary["baseline"]["estimated_cost_usd"] == 0.0
    assert "# Eval Baseline" in markdown
    assert "routing" not in markdown
    assert "`time`" in markdown


def test_write_baseline_report_writes_markdown():
    path = _workspace_file("EVAL_BASELINE.md")
    summary = baseline_summary(
        [{"id": "time", "input": "Que horas sao?", "expected": {"profile": "local_safe"}}],
    )

    result = write_baseline_report(summary, path)

    assert result["written"] is True
    assert path.read_text(encoding="utf-8").startswith("# Eval Baseline")


def test_evalclaw_baseline_cli_writes_report():
    cases = _workspace_file("cases.jsonl")
    report = cases.parent / "baseline.md"
    cases.write_text(
        json.dumps({"id": "time", "input": "Que horas sao?", "expected": {"profile": "local_safe"}}) + "\n",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "evalclaw.py"),
            "baseline",
            "--cases",
            str(cases),
            "--output",
            str(report),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    summary = json.loads(completed.stdout)
    assert summary["report"]["written"] is True
    assert report.exists()
