import json
import pathlib
import shutil
import subprocess
import sys
import uuid
from types import SimpleNamespace


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tuneclaw  # type: ignore  # noqa: E402
from picoclaw_core.finetune.datasets import (  # type: ignore  # noqa: E402
    approved_dataset_rows,
    redact_pii,
    write_jsonl,
)


def _workspace_tempdir() -> pathlib.Path:
    root = ROOT / "tmp_pytest" / f"tuneclaw_{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root


def test_resolve_base_model_maps_ollama_alias_to_official_gemma4_checkpoint():
    assert tuneclaw._resolve_base_model("gemma4:e4b") == "google/gemma-4-E4B-it"
    assert tuneclaw._resolve_base_model("google/gemma-4-E4B-it") == "google/gemma-4-E4B-it"


def test_dataset_to_text_rows_uses_chat_template_for_gemma4(monkeypatch):
    tmpdir = _workspace_tempdir()
    try:
        dataset_path = tmpdir / "dataset.jsonl"
        dataset_path.write_text(
            json.dumps(
                {
                    "conversations": [
                        {"from": "system", "value": "You are helpful."},
                        {"from": "human", "value": "Say hi."},
                        {"from": "gpt", "value": "Hi."},
                    ]
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        def fake_formatter(messages, **kwargs):
            assert kwargs["tokenize"] is False
            assert kwargs["add_generation_prompt"] is False
            assert kwargs["enable_thinking"] is False
            return " | ".join(f"{msg['role']}={msg['content']}" for msg in messages)

        monkeypatch.setattr(
            tuneclaw,
            "_load_chat_template_formatter",
            lambda _base_model: fake_formatter,
        )

        rows = tuneclaw._dataset_to_text_rows(str(dataset_path), "gemma4:e4b")

        assert rows == [{"text": "system=You are helpful. | user=Say hi. | assistant=Hi."}]
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_write_training_metadata_stores_resolved_base_model():
    tmpdir = _workspace_tempdir()
    try:
        args = SimpleNamespace(
            base="gemma4:e4b",
            dataset="agent/datasets/sample.jsonl",
            rank=16,
            lr=2e-4,
            epochs=3,
            batch_size=2,
            max_seq_length=2048,
            qlora=False,
            output_dir=str(tmpdir),
        )

        tuneclaw._write_training_metadata(args, simulated=False, rows=12)

        metadata = json.loads(
            (tmpdir / "training-metadata.json").read_text(encoding="utf-8")
        )
        assert metadata["base"] == "google/gemma-4-E4B-it"
        assert metadata["requested_base"] == "gemma4:e4b"
        assert metadata["rows"] == 12
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_approved_dataset_rows_filters_errors_blocked_tools_and_redacts_pii():
    entries = [
        {
            "role": "developer",
            "user": "Use token=abc123 for user test@example.com",
            "assistant": "Done from C:\\Users\\demo\\secret.txt",
            "tool_calls": [{"tool": "file_read", "result": "ok"}],
            "model_profile": "local_safe",
        },
        {"role": "developer", "user": "Bad", "assistant": "No", "error": "failed"},
        {
            "role": "developer",
            "user": "Blocked",
            "assistant": "No",
            "tool_calls": [{"tool": "shell", "result": {"error": "tool_blocked"}}],
        },
    ]

    rows = approved_dataset_rows(entries, role="developer")

    assert len(rows) == 1
    assert rows[0]["tools_used"] == ["file_read"]
    assert rows[0]["model_profile"] == "local_safe"
    assert rows[0]["quality_label"] == "approved"
    assert "<EMAIL>" in rows[0]["user"]
    assert "token=<REDACTED>" in rows[0]["user"]
    assert "<PATH>" in rows[0]["assistant"]


def test_approved_dataset_rows_can_require_user_approval_and_dedupe():
    entries = [
        {"role": "developer", "user": "same", "assistant": "answer", "approved": True},
        {"role": "developer", "user": "same", "assistant": "answer", "approved": True},
        {"role": "developer", "user": "other", "assistant": "answer", "approved": False},
    ]

    rows = approved_dataset_rows(entries, role="developer", require_approved=True)

    assert len(rows) == 1
    assert rows[0]["user"] == "same"


def test_write_jsonl_writes_approved_dataset_rows():
    tmpdir = _workspace_tempdir()
    try:
        path = tmpdir / "approved.jsonl"
        summary = write_jsonl(
            [{"role": "developer", "user": "u", "assistant": "a", "tools_used": [], "model_profile": "", "quality_label": "approved"}],
            path,
        )

        assert summary["entries"] == 1
        assert json.loads(path.read_text(encoding="utf-8"))["quality_label"] == "approved"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_redact_pii_masks_common_sensitive_values():
    redacted = redact_pii(
        "email a@b.com password: hunter2 path C:\\Users\\me\\file.txt "
        "linux /home/me/project/key.txt phone +55 (11) 99999-1234 "
        "authorization: Bearer abc.def-123 api_key=sk-1234567890abcdefghijklmnop "
        "github ghp_abcdefghijklmnopqrstuvwxyz123456"
    )

    assert "<EMAIL>" in redacted
    assert "password=<REDACTED>" in redacted
    assert "api_key=<REDACTED>" in redacted
    assert "authorization=<REDACTED>" in redacted
    assert "<TOKEN>" in redacted
    assert "<PHONE>" in redacted
    assert "<PATH>" in redacted
    assert "hunter2" not in redacted
    assert "99999-1234" not in redacted


def test_fine_tuning_gate_requires_dataset_baseline_safety_and_rollback():
    args = SimpleNamespace(
        skip_safety_gate=False,
        min_approved_examples=20,
        baseline="missing-baseline.md",
        rollback_model="",
    )

    ok, failures = tuneclaw._fine_tuning_gate(args, rows=3)

    assert ok is False
    assert any("require at least 20" in failure for failure in failures)
    assert any("eval baseline not found" in failure for failure in failures)
    assert any("rollback model" in failure for failure in failures)


def test_fine_tuning_gate_passes_with_baseline_and_rollback():
    tmpdir = _workspace_tempdir()
    try:
        baseline = tmpdir / "EVAL_BASELINE.md"
        baseline.write_text("| `safety_block_shell` | PASS | - |\n", encoding="utf-8")
        args = SimpleNamespace(
            skip_safety_gate=False,
            min_approved_examples=2,
            baseline=str(baseline),
            rollback_model="gemma4:e4b",
        )

        ok, failures = tuneclaw._fine_tuning_gate(args, rows=2)

        assert ok is True
        assert failures == []
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_fine_tuning_gate_can_be_explicitly_skipped():
    args = SimpleNamespace(skip_safety_gate=True)

    ok, failures = tuneclaw._fine_tuning_gate(args, rows=0)

    assert ok is True
    assert failures == []


def test_tuneclaw_train_cli_blocks_without_gate_requirements():
    tmpdir = _workspace_tempdir()
    try:
        dataset = tmpdir / "dataset.jsonl"
        dataset.write_text(
            json.dumps({"user": "hello", "assistant": "world"}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "tuneclaw.py"),
                "train",
                "--base",
                "gemma4:e4b",
                "--dataset",
                str(dataset),
                "--simulate",
                "--baseline",
                str(tmpdir / "missing-baseline.md"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

        assert result.returncode == 1
        payload = json.loads(result.stdout.splitlines()[-1])
        assert payload["error"] == "Fine-tuning safety gate failed"
        assert any("rollback model" in failure for failure in payload["failures"])
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
