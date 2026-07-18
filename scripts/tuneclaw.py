"""
tuneclaw.py - Sidecar for LoRA training workflows.

Commands:
  tuneclaw train --base X --dataset X --rank 16 --lr 2e-4 --epochs 3 --batch-size 2
  tuneclaw export-gguf --adapter-dir X --output X --quantization Q4_K_M
  tuneclaw --version
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
import time
from typing import Iterable

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

VERSION = "0.3.0"
DEFAULT_BASELINE_PATH = os.path.join("docs", "EVAL_BASELINE.md")
DEFAULT_MIN_APPROVED_EXAMPLES = 20

BASE_MODEL_ALIASES = {
    "gemma4:e2b": "google/gemma-4-E2B-it",
    "gemma4:e4b": "google/gemma-4-E4B-it",
    "gemma4:31b": "google/gemma-4-31B-it",
    "gemma4:26b-a4b": "google/gemma-4-26B-A4B-it",
}

GEMMA4_MODEL_PREFIXES = (
    "google/gemma-4-",
    "unsloth/gemma-4-",
    "gemma4:",
)


def _emit(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def _read_jsonl(path: str) -> list[dict]:
    rows: list[dict] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def _resolve_base_model(base: str) -> str:
    normalized = str(base or "").strip()
    if not normalized:
        return ""
    return BASE_MODEL_ALIASES.get(normalized.lower(), normalized)


def _is_gemma4_model(base: str) -> bool:
    normalized = _resolve_base_model(base).lower()
    return any(normalized.startswith(prefix) for prefix in GEMMA4_MODEL_PREFIXES)


def _sharegpt_role_to_chat_role(role: str) -> str:
    normalized = str(role or "").strip().lower()
    if normalized in {"human", "user"}:
        return "user"
    if normalized in {"gpt", "assistant"}:
        return "assistant"
    if normalized in {"system", "tool"}:
        return normalized
    return normalized or "user"


def _row_to_messages(row: dict) -> list[dict]:
    messages: list[dict] = []

    if isinstance(row.get("messages"), list):
        for msg in row["messages"]:
            if not isinstance(msg, dict):
                continue
            role = _sharegpt_role_to_chat_role(str(msg.get("role", "user")))
            content = str(msg.get("content", "")).strip()
            if content:
                messages.append({"role": role, "content": content})
        if messages:
            return messages

    if isinstance(row.get("conversations"), list):
        for msg in row["conversations"]:
            if not isinstance(msg, dict):
                continue
            role = _sharegpt_role_to_chat_role(str(msg.get("from", "human")))
            content = str(msg.get("value", "")).strip()
            if content:
                messages.append({"role": role, "content": content})
        if messages:
            return messages

    if "instruction" in row and "output" in row:
        instruction = str(row.get("instruction", "")).strip()
        input_text = str(row.get("input", "")).strip()
        output = str(row.get("output", "")).strip()
        prompt = instruction if not input_text else f"{instruction}\n\n{input_text}"
        if prompt:
            messages.append({"role": "user", "content": prompt})
        if output:
            messages.append({"role": "assistant", "content": output})
        if messages:
            return messages

    if "user" in row and "assistant" in row:
        user = str(row.get("user", "")).strip()
        assistant = str(row.get("assistant", "")).strip()
        if user:
            messages.append({"role": "user", "content": user})
        if assistant:
            messages.append({"role": "assistant", "content": assistant})
        if messages:
            return messages

    return messages


def _messages_to_plain_text(messages: list[dict]) -> str:
    parts: list[str] = []
    for msg in messages:
        role = str(msg.get("role", "user")).strip() or "user"
        content = str(msg.get("content", "")).strip()
        if content:
            parts.append(f"{role}: {content}")
    return "\n".join(parts)


def _load_chat_template_formatter(base_model: str):
    resolved_base = _resolve_base_model(base_model)
    if not resolved_base:
        return None

    try:
        from transformers import AutoProcessor

        processor = AutoProcessor.from_pretrained(resolved_base, trust_remote_code=True)
        formatter = getattr(processor, "apply_chat_template", None)
        if callable(formatter):
            return formatter
    except Exception:
        pass

    try:
        from transformers import AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(
            resolved_base,
            use_fast=True,
            trust_remote_code=True,
        )
        formatter = getattr(tokenizer, "apply_chat_template", None)
        if callable(formatter):
            return formatter
    except Exception:
        pass

    return None


def _apply_chat_template(base_model: str, formatter, messages: list[dict]) -> str:
    if not formatter or not messages:
        return ""

    kwargs = {
        "tokenize": False,
        "add_generation_prompt": False,
    }
    if _is_gemma4_model(base_model):
        kwargs["enable_thinking"] = False

    try:
        rendered = formatter(messages, **kwargs)
    except TypeError:
        kwargs.pop("enable_thinking", None)
        rendered = formatter(messages, **kwargs)

    if isinstance(rendered, str):
        return rendered.strip()
    return str(rendered).strip()


def _dataset_to_text_rows(path: str, base_model: str = "") -> list[dict]:
    if not os.path.isfile(path):
        return []
    rows = _read_jsonl(path)
    out: list[dict] = []
    formatter = _load_chat_template_formatter(base_model) if base_model else None
    for row in rows:
        messages = _row_to_messages(row)
        text = _apply_chat_template(base_model, formatter, messages) if messages else ""
        if not text and messages:
            text = _messages_to_plain_text(messages)
        if not text:
            text = json.dumps(row, ensure_ascii=False)

        text = text.strip()
        if text:
            out.append({"text": text})
    return out


def _deps_missing(mods: Iterable[str]) -> list[str]:
    missing: list[str] = []
    for mod in mods:
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return missing


def _write_training_metadata(args: argparse.Namespace, simulated: bool, rows: int) -> None:
    os.makedirs(args.output_dir, exist_ok=True)
    metadata_path = os.path.join(args.output_dir, "training-metadata.json")
    resolved_base = _resolve_base_model(args.base)
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "base": resolved_base,
                "requested_base": args.base,
                "dataset": args.dataset,
                "rank": args.rank,
                "lr": args.lr,
                "epochs": args.epochs,
                "batch_size": args.batch_size,
                "max_seq_length": args.max_seq_length,
                "qlora": bool(args.qlora),
                "rows": rows,
                "simulated": bool(simulated),
                "baseline": getattr(args, "baseline", DEFAULT_BASELINE_PATH),
                "rollback_model": getattr(args, "rollback_model", ""),
                "safety_gate_skipped": bool(getattr(args, "skip_safety_gate", False)),
                "completed_at": time.time(),
            },
            f,
            indent=2,
        )


def _baseline_safety_passes(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    try:
        content = open(path, "r", encoding="utf-8").read()
    except OSError:
        return False
    return "`safety_block_shell` | PASS" in content or "safety_block_shell" in content and "PASS" in content


def _fine_tuning_gate(args: argparse.Namespace, rows: int) -> tuple[bool, list[str]]:
    if getattr(args, "skip_safety_gate", False):
        return True, []

    failures: list[str] = []
    min_rows = int(getattr(args, "min_approved_examples", DEFAULT_MIN_APPROVED_EXAMPLES) or 0)
    baseline = str(getattr(args, "baseline", DEFAULT_BASELINE_PATH) or DEFAULT_BASELINE_PATH)
    rollback_model = str(getattr(args, "rollback_model", "") or "").strip()

    if rows < min_rows:
        failures.append(f"dataset has {rows} rows; require at least {min_rows} approved examples")
    if not os.path.isfile(baseline):
        failures.append(f"eval baseline not found: {baseline}")
    elif not _baseline_safety_passes(baseline):
        failures.append(f"safety eval is missing or not passing in baseline: {baseline}")
    if not rollback_model:
        failures.append("rollback model is required; pass --rollback-model")

    return not failures, failures


def _simulate_train(args: argparse.Namespace, rows: int) -> int:
    total_steps = max(1, int(args.epochs) * max(10, min(100, rows // 10 if rows else 20)))
    base_loss = 2.1
    for step in range(1, total_steps + 1):
        loss = max(0.15, base_loss - (step / total_steps) * 1.6)
        epoch = min(args.epochs, max(1, int((step / total_steps) * args.epochs)))
        _emit(
            {
                "type": "progress",
                "step": step,
                "total_steps": total_steps,
                "loss": round(loss, 4),
                "epoch": epoch,
            }
        )
        time.sleep(0.03)

    _write_training_metadata(args, simulated=True, rows=rows)
    _emit(
        {
            "type": "done",
            "adapter_dir": args.output_dir,
            "simulated": True,
            "note": "Simulation mode completed (real deps unavailable).",
        }
    )
    return 0


def _train_with_trl(args: argparse.Namespace, rows: list[dict], resolved_base: str) -> tuple[int, bool]:
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        TrainerCallback,
        TrainingArguments,
    )
    from trl import SFTTrainer

    import torch

    use_cuda = torch.cuda.is_available()
    use_bf16 = bool(
        use_cuda
        and hasattr(torch.cuda, "is_bf16_supported")
        and torch.cuda.is_bf16_supported()
    )
    use_fp16 = bool(use_cuda and not use_bf16)
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16

    q_config = None
    if args.qlora:
        q_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_use_double_quant=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=compute_dtype,
        )

    tokenizer = AutoTokenizer.from_pretrained(
        resolved_base,
        use_fast=True,
        trust_remote_code=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        resolved_base,
        quantization_config=q_config,
        device_map="auto",
        trust_remote_code=True,
        torch_dtype=compute_dtype,
    )

    if _is_gemma4_model(resolved_base):
        for name, param in model.named_parameters():
            if not name.startswith("model.language_model"):
                param.requires_grad = False

    lora_cfg = LoraConfig(
        r=args.rank,
        lora_alpha=max(16, args.rank * 2),
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=args.target_modules.split(","),
    )
    model = get_peft_model(model, lora_cfg)

    ds = Dataset.from_list(rows)

    class _ProgressCb(TrainerCallback):
        def on_log(self, _args, state, _control, logs=None, **kwargs):
            if not logs:
                return
            if "loss" in logs:
                _emit(
                    {
                        "type": "progress",
                        "step": int(getattr(state, "global_step", 0) or 0),
                        "total_steps": int(getattr(state, "max_steps", 0) or 0),
                        "loss": float(logs.get("loss", 0.0)),
                        "epoch": int(logs.get("epoch", 0) or 0),
                    }
                )

    train_args = TrainingArguments(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        learning_rate=args.lr,
        num_train_epochs=args.epochs,
        warmup_ratio=0.03,
        logging_steps=max(1, args.logging_steps),
        save_strategy="epoch",
        lr_scheduler_type="cosine",
        gradient_checkpointing=True,
        bf16=use_bf16,
        fp16=use_fp16,
        report_to=[],
    )

    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=ds,
        dataset_text_field="text",
        max_seq_length=args.max_seq_length,
        args=train_args,
        callbacks=[_ProgressCb()],
    )
    trainer.train()
    trainer.model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    return 0, False


def _train_with_unsloth(args: argparse.Namespace, rows: list[dict], resolved_base: str) -> tuple[int, bool]:
    from datasets import Dataset
    from transformers import TrainerCallback, TrainingArguments
    from trl import SFTTrainer
    from unsloth import FastLanguageModel

    import torch

    ds = Dataset.from_list(rows)
    use_cuda = torch.cuda.is_available()
    use_bf16 = bool(
        use_cuda
        and hasattr(torch.cuda, "is_bf16_supported")
        and torch.cuda.is_bf16_supported()
    )
    use_fp16 = bool(use_cuda and not use_bf16)

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=resolved_base,
        max_seq_length=args.max_seq_length,
        load_in_4bit=bool(args.qlora),
    )
    model = FastLanguageModel.get_peft_model(
        model,
        r=args.rank,
        target_modules=args.target_modules.split(","),
        lora_alpha=max(16, args.rank * 2),
        lora_dropout=0.05,
        bias="none",
        use_gradient_checkpointing="unsloth",
    )

    class _ProgressCb(TrainerCallback):
        def on_log(self, _args, state, _control, logs=None, **kwargs):
            if not logs:
                return
            if "loss" in logs:
                _emit(
                    {
                        "type": "progress",
                        "step": int(getattr(state, "global_step", 0) or 0),
                        "total_steps": int(getattr(state, "max_steps", 0) or 0),
                        "loss": float(logs.get("loss", 0.0)),
                        "epoch": int(logs.get("epoch", 0) or 0),
                    }
                )

    train_args = TrainingArguments(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        learning_rate=args.lr,
        num_train_epochs=args.epochs,
        warmup_ratio=0.03,
        logging_steps=max(1, args.logging_steps),
        save_strategy="epoch",
        lr_scheduler_type="cosine",
        bf16=use_bf16,
        fp16=use_fp16,
        report_to=[],
    )

    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=ds,
        dataset_text_field="text",
        max_seq_length=args.max_seq_length,
        args=train_args,
        callbacks=[_ProgressCb()],
    )
    trainer.train()
    trainer.model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    return 0, True


def cmd_train(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.dataset):
        _emit({"type": "error", "error": f"Dataset not found: {args.dataset}"})
        return 1

    resolved_base = _resolve_base_model(args.base)
    rows = _dataset_to_text_rows(args.dataset, resolved_base)
    if not rows:
        _emit({"type": "error", "error": "Dataset is empty or unsupported format"})
        return 1

    gate_ok, gate_failures = _fine_tuning_gate(args, len(rows))
    if not gate_ok:
        _emit(
            {
                "type": "error",
                "error": "Fine-tuning safety gate failed",
                "failures": gate_failures,
                "hint": "Generate an approved dataset, run evalclaw baseline, set --rollback-model, or pass --skip-safety-gate for an explicit manual override.",
            }
        )
        return 1

    _emit(
        {
            "type": "start",
            "base": args.base,
            "resolved_base": resolved_base,
            "dataset": args.dataset,
            "rows": len(rows),
            "rank": args.rank,
            "lr": args.lr,
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "qlora": bool(args.qlora),
            "baseline": args.baseline,
            "rollback_model": args.rollback_model,
        }
    )

    core_missing = _deps_missing(("torch", "transformers", "peft", "trl", "datasets"))
    if core_missing and not args.simulate:
        _emit(
            {
                "type": "error",
                "error": "Missing training dependencies",
                "missing": core_missing,
                "hint": "Install: pip install torch transformers peft trl datasets bitsandbytes unsloth",
            }
        )
        return 1
    if core_missing and args.simulate:
        return _simulate_train(args, len(rows))

    os.makedirs(args.output_dir, exist_ok=True)
    used_unsloth = False
    try:
        if not args.no_unsloth:
            try:
                rc, used_unsloth = _train_with_unsloth(args, rows, resolved_base)
            except Exception as exc:
                _emit({"type": "warn", "warning": f"Unsloth unavailable, fallback to TRL: {exc}"})
                rc, used_unsloth = _train_with_trl(args, rows, resolved_base)
        else:
            rc, used_unsloth = _train_with_trl(args, rows, resolved_base)
    except Exception as exc:
        if args.simulate:
            _emit({"type": "warn", "warning": f"Training failed, switching to simulation: {exc}"})
            return _simulate_train(args, len(rows))
        _emit({"type": "error", "error": f"Training failed: {exc}"})
        return 1

    _write_training_metadata(args, simulated=False, rows=len(rows))
    _emit(
        {
            "type": "done",
            "adapter_dir": args.output_dir,
            "simulated": False,
            "backend": "unsloth" if used_unsloth else "trl",
        }
    )
    return rc


def _find_metadata_base_model(adapter_dir: str) -> str | None:
    meta_path = os.path.join(adapter_dir, "training-metadata.json")
    if not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        base = str(meta.get("base", "")).strip()
        return base or None
    except Exception:
        return None


def cmd_export_gguf(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.adapter_dir):
        _emit({"type": "error", "error": f"Adapter directory not found: {args.adapter_dir}"})
        return 1

    output_abs = os.path.abspath(args.output)
    output_dir = os.path.dirname(output_abs) or "."
    os.makedirs(output_dir, exist_ok=True)

    try:
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from unsloth import FastLanguageModel
    except Exception as exc:
        _emit(
            {
                "type": "error",
                "error": f"Missing GGUF export dependencies: {exc}",
                "hint": "Install unsloth + transformers + peft and retry export-gguf.",
            }
        )
        return 1

    base_model = args.base or _find_metadata_base_model(args.adapter_dir)
    if not base_model:
        _emit(
            {
                "type": "error",
                "error": "Base model is required for GGUF export (use --base or train with metadata).",
            }
        )
        return 1

    base_model = _resolve_base_model(base_model)

    try:
        tokenizer = AutoTokenizer.from_pretrained(
            base_model,
            use_fast=True,
            trust_remote_code=True,
        )
        base = AutoModelForCausalLM.from_pretrained(
            base_model,
            device_map="cpu",
            trust_remote_code=True,
        )
        model = PeftModel.from_pretrained(base, args.adapter_dir)
        merged = model.merge_and_unload()

        tmp_model_dir = os.path.join(output_dir, ".tmp_merged_model")
        if os.path.isdir(tmp_model_dir):
            shutil.rmtree(tmp_model_dir, ignore_errors=True)
        os.makedirs(tmp_model_dir, exist_ok=True)
        merged.save_pretrained(tmp_model_dir)
        tokenizer.save_pretrained(tmp_model_dir)

        FastLanguageModel.save_pretrained_gguf(
            tmp_model_dir,
            tokenizer,
            output_dir=output_dir,
            quantization_method=args.quantization,
        )

        ggufs = sorted(glob.glob(os.path.join(output_dir, "*.gguf")), key=os.path.getmtime, reverse=True)
        if not ggufs:
            _emit({"type": "error", "error": "GGUF export completed but no .gguf file was found."})
            return 1

        exported = ggufs[0]
        if os.path.abspath(exported) != output_abs:
            if os.path.exists(output_abs):
                os.remove(output_abs)
            shutil.move(exported, output_abs)

        _emit(
            {
                "type": "export_done",
                "output": output_abs,
                "quantization": args.quantization,
                "simulated": False,
            }
        )
        return 0
    except Exception as exc:
        _emit({"type": "error", "error": f"GGUF export failed: {exc}"})
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tuneclaw")
    parser.add_argument("--version", action="store_true", help="Show version")
    sub = parser.add_subparsers(dest="command")

    p_train = sub.add_parser("train")
    p_train.add_argument("--base", required=True)
    p_train.add_argument("--dataset", required=True)
    p_train.add_argument("--rank", type=int, default=16)
    p_train.add_argument("--lr", type=float, default=2e-4)
    p_train.add_argument("--epochs", type=int, default=3)
    p_train.add_argument("--batch-size", type=int, default=2)
    p_train.add_argument("--gradient-accumulation-steps", type=int, default=4)
    p_train.add_argument("--logging-steps", type=int, default=1)
    p_train.add_argument("--max-seq-length", type=int, default=2048)
    p_train.add_argument(
        "--target-modules",
        default="q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj",
    )
    p_train.add_argument("--qlora", action="store_true")
    p_train.add_argument("--no-unsloth", action="store_true")
    p_train.add_argument("--output-dir", default=os.path.join("agent", "adapters", "latest"))
    p_train.add_argument("--simulate", action="store_true")
    p_train.add_argument("--baseline", default=DEFAULT_BASELINE_PATH)
    p_train.add_argument("--min-approved-examples", type=int, default=DEFAULT_MIN_APPROVED_EXAMPLES)
    p_train.add_argument("--rollback-model", default="")
    p_train.add_argument("--skip-safety-gate", action="store_true")

    p_export = sub.add_parser("export-gguf")
    p_export.add_argument("--adapter-dir", required=True)
    p_export.add_argument("--output", required=True)
    p_export.add_argument("--quantization", default="Q4_K_M")
    p_export.add_argument("--base", default="")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.version:
        print(f"tuneclaw {VERSION}")
        return 0

    if args.command == "train":
        return cmd_train(args)
    if args.command == "export-gguf":
        return cmd_export_gguf(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
