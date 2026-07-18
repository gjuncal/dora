#!/usr/bin/env python3
"""
ToneClaw perf baseline (WP-01): cold/warm timing of sidecars, telemetry, MiniRAG,
and disk footprint of agent data. Turns the hypotheses in
docs/PLANO_IMPLEMENTACAO_MELHORIAS_PERFORMANCE_MESTRADO.md (section 4) into numbers.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import subprocess
import sys
import time
from typing import Any

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


ROOT = pathlib.Path(__file__).resolve().parent.parent
BINARIES_DIR = ROOT / "src-tauri" / "binaries"
AGENT_DIR = ROOT / "agent"
TELEMETRY_DIR = AGENT_DIR / "telemetry_v1"
BASELINE_JSONL = TELEMETRY_DIR / "perf_baseline.jsonl"
BASELINE_MD = ROOT / "docs" / "PERF_BASELINE.md"
BIN_SUFFIX = "-x86_64-pc-windows-msvc.exe"

SIDECARS = ["picoclaw", "himalaya", "vja", "gogcli", "minirag", "dpdispatcher", "tuneclaw"]

MANUAL_METRICS_TEXT = """\
As metricas abaixo dependem do app Tauri rodando (janela + Ollama + navegacao) e nao
sao coletadas por este script. Meca manualmente e cole o resultado neste documento
ou registre em `docs/PERF_BASELINE.md` como uma nova secao datada.

1. **Startup do app Tauri** (processo -> janela -> primeiro render util): anote o
   timestamp do lancamento do processo e o timestamp em que a janela principal
   renderiza o layout (`(app)/layout.tsx`); diferenca em ms.
2. **Tempo ate o chat ficar interativo** (mount -> pronto para digitar): cronometrar
   da navegacao ate `/` ate o campo de input aceitar foco/digitacao.
3. **Tempo ate primeiro token** (enter -> primeiro evento `thinking`/conteudo),
   local e MAX: usar o devtools (Network/Console) ou instrumentar `use-chat.ts`
   temporariamente com `performance.now()`.
4. **Tokens/s durante stream local** (modelo principal): contar tokens do evento
   final dividido pelo tempo total de stream.
5. **Memoria RSS** do processo Tauri e de cada sidecar ativo: no Windows,
   `Get-Process | Where-Object { $_.ProcessName -match 'toneclaw|picoclaw|ollama' } |
   Select-Object ProcessName, Id, WorkingSet64` (PowerShell) ou `tasklist /v`.
10. **Renders do componente de mensagens** durante um stream de 500 tokens: usar o
    React Profiler (aba Profiler do React DevTools) e contar commits do container
    de chat.
12. **Subprocessos spawnados por navegacao** entre as 8 paginas: `src/lib/cli/executor.ts`
    expoe `getSpawnCount()`/`resetSpawnCount()` (contador dev-only, incrementado a
    cada `execTool`/`checkBinary`/`execToolStream*`). Chamar `resetSpawnCount()` antes
    de navegar pelas paginas e ler `getSpawnCount()` ao final; os spawns tambem
    aparecem no console via `console.debug("[executor] spawn #...")`.
13. **Tempo total do health check do StatusBar** (mount -> estado final): observar o
    tempo entre o mount do `StatusBar` e a resolucao de `getHealthStatus()` (usar o
    devtools Performance tab ou um `console.time`/`console.timeEnd` temporario ao
    redor da chamada em `use-tool-status.ts`).
"""


def _bin_path(name: str) -> pathlib.Path:
    return BINARIES_DIR / f"{name}{BIN_SUFFIX}"


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    k = (len(ordered) - 1) * (pct / 100)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ordered[int(k)]
    return ordered[f] * (c - k) + ordered[c] * (k - f)


def _human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f}{unit}"
        num /= 1024
    return f"{num:.1f}TB"


def _run(cmd: list[str], timeout: int) -> tuple[int, str, str, float]:
    start = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        elapsed_ms = (time.perf_counter() - start) * 1000
        return proc.returncode, proc.stdout, proc.stderr, elapsed_ms
    except OSError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return 127, "", str(exc), elapsed_ms
    except subprocess.TimeoutExpired:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return 124, "", f"timeout after {timeout}s", elapsed_ms


def _time_samples(cmd: list[str], samples: int, timeout: int = 20) -> dict[str, Any]:
    timings: list[float] = []
    errors: list[dict[str, Any]] = []
    for i in range(samples):
        code, _out, err, elapsed = _run(cmd, timeout=timeout)
        timings.append(elapsed)
        if code != 0:
            errors.append({"sample": i, "code": code, "stderr": err[:300]})

    warm = timings[1:] if len(timings) > 1 else timings
    return {
        "cmd": cmd,
        "samples_ms": [round(t, 2) for t in timings],
        "cold_ms": round(timings[0], 2) if timings else None,
        "warm_p50_ms": round(_percentile(warm, 50), 2) if warm else None,
        "warm_p95_ms": round(_percentile(warm, 95), 2) if warm else None,
        "p50_ms": round(_percentile(timings, 50), 2) if timings else None,
        "p95_ms": round(_percentile(timings, 95), 2) if timings else None,
        "errors": errors,
    }


def measure_sidecar_versions(samples: int) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for name in SIDECARS:
        path = _bin_path(name)
        if not path.exists():
            results[name] = {"error": f"binary not found: {path}"}
            continue
        results[name] = _time_samples([str(path), "--version"], samples=samples, timeout=15)
    return results


def measure_picoclaw_status(samples: int) -> dict[str, Any]:
    path = _bin_path("picoclaw")
    if not path.exists():
        return {"error": f"binary not found: {path}"}
    return _time_samples([str(path), "status"], samples=samples, timeout=20)


def measure_sessions_list(samples: int) -> dict[str, Any]:
    path = _bin_path("picoclaw")
    if not path.exists():
        return {"error": f"binary not found: {path}"}
    return _time_samples([str(path), "sessions", "list", "--limit", "20"], samples=samples, timeout=20)


def measure_telemetry_summary(samples: int, limit: int = 5000) -> dict[str, Any]:
    path = _bin_path("picoclaw")
    if not path.exists():
        return {"error": f"binary not found: {path}"}
    return _time_samples([str(path), "telemetry", "summary", "--limit", str(limit)], samples=samples, timeout=30)


def measure_minirag_query(samples: int, query_text: str = "PFOA adsorption MXene") -> dict[str, Any]:
    path = _bin_path("minirag")
    if not path.exists():
        return {"error": f"binary not found: {path}"}
    return _time_samples([str(path), "query", "--text", query_text, "--top-k", "5"], samples=samples, timeout=30)


def _dir_size_bytes(path: pathlib.Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                continue
    return total


def measure_sizes() -> dict[str, Any]:
    entries = {
        "agent_dbs": sum(_dir_size_bytes(p) for p in AGENT_DIR.glob("*.db")) if AGENT_DIR.exists() else 0,
        "agent_history": _dir_size_bytes(AGENT_DIR / "history"),
        "agent_sessions": _dir_size_bytes(AGENT_DIR / "sessions"),
        "agent_telemetry_v1": _dir_size_bytes(TELEMETRY_DIR),
        "out_dir": _dir_size_bytes(ROOT / "out"),
    }

    installer_dir = ROOT / "src-tauri" / "target"
    installer = None
    if installer_dir.exists():
        for candidate in installer_dir.rglob("*.exe"):
            name = candidate.name.lower()
            if "setup" in name or "installer" in name:
                installer = candidate
                break

    return {
        "bytes": entries,
        "human": {k: _human_size(v) for k, v in entries.items()},
        "installer_path": str(installer) if installer else None,
        "installer_bytes": installer.stat().st_size if installer else None,
    }


def collect_baseline(samples: int, skip_slow: bool = False) -> dict[str, Any]:
    started_at = time.time()
    record: dict[str, Any] = {
        "timestamp": started_at,
        "samples": samples,
        "sidecar_versions": measure_sidecar_versions(samples),
        "picoclaw_status": measure_picoclaw_status(samples),
        "sessions_list": measure_sessions_list(samples),
        "sizes": measure_sizes(),
    }
    if not skip_slow:
        record["telemetry_summary"] = measure_telemetry_summary(samples)
        record["minirag_query"] = measure_minirag_query(samples)
    record["duration_s"] = round(time.time() - started_at, 2)
    return record


def append_jsonl(record: dict[str, Any]) -> None:
    TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)
    with open(BASELINE_JSONL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=True) + "\n")


def _metric_block(metric: dict[str, Any]) -> str:
    if "error" in metric:
        return f"Erro: {metric['error']}\n"
    lines = [
        "| Amostras | Cold (ms) | Warm p50 (ms) | Warm p95 (ms) | Erros |",
        "|---|---|---|---|---|",
        f"| {len(metric['samples_ms'])} | {metric['cold_ms']} | {metric['warm_p50_ms']} | "
        f"{metric['warm_p95_ms']} | {len(metric['errors'])} |",
    ]
    return "\n".join(lines) + "\n"


def render_markdown(record: dict[str, Any]) -> str:
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(record["timestamp"]))
    lines: list[str] = []
    lines.append("# Baseline de performance (WP-01)")
    lines.append("")
    lines.append(f"Gerado em: {ts}. Amostras por metrica: {record['samples']}.")
    lines.append("")
    lines.append(
        "Historico completo de execucoes em `agent/telemetry_v1/perf_baseline.jsonl` "
        "(uma linha JSON por execucao de `npm run perf:baseline`)."
    )
    lines.append("")
    lines.append("## 1. Cold/warm start dos sidecars (`--version`)")
    lines.append("")
    lines.append("| Binario | Amostras | Cold (ms) | Warm p50 (ms) | Warm p95 (ms) | Erros |")
    lines.append("|---|---|---|---|---|---|")
    for name, m in record["sidecar_versions"].items():
        if "error" in m:
            lines.append(f"| {name} | - | - | - | - | {m['error']} |")
            continue
        lines.append(
            f"| {name} | {len(m['samples_ms'])} | {m['cold_ms']} | {m['warm_p50_ms']} | "
            f"{m['warm_p95_ms']} | {len(m['errors'])} |"
        )
    lines.append("")
    lines.append("## 2. `picoclaw status`")
    lines.append("")
    lines.append(_metric_block(record["picoclaw_status"]))
    lines.append("## 3. `picoclaw sessions list --limit 20`")
    lines.append("")
    lines.append(_metric_block(record["sessions_list"]))
    if "telemetry_summary" in record:
        lines.append("## 4. `picoclaw telemetry summary --limit 5000`")
        lines.append("")
        lines.append(_metric_block(record["telemetry_summary"]))
    if "minirag_query" in record:
        lines.append("## 5. `minirag query` (corpus atual)")
        lines.append("")
        lines.append(_metric_block(record["minirag_query"]))
    lines.append("## 6. Tamanhos em disco")
    lines.append("")
    lines.append("| Item | Tamanho |")
    lines.append("|---|---|")
    for key, human in record["sizes"]["human"].items():
        lines.append(f"| {key} | {human} |")
    if record["sizes"].get("installer_path"):
        lines.append(
            f"| installer ({record['sizes']['installer_path']}) | "
            f"{_human_size(record['sizes']['installer_bytes'])} |"
        )
    lines.append("")
    lines.append("## 7. Metricas manuais (nao automatizadas por este script)")
    lines.append("")
    lines.append(MANUAL_METRICS_TEXT)
    lines.append(f"Duracao total da coleta automatizada: {record['duration_s']}s.")
    lines.append("")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect ToneClaw performance baseline (WP-01).")
    parser.add_argument("--samples", type=int, default=10, help="samples per timed command (default 10)")
    parser.add_argument(
        "--skip-slow",
        action="store_true",
        help="skip telemetry summary and minirag query (useful for quick/CI runs)",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="print JSON to stdout instead of writing perf_baseline.jsonl/PERF_BASELINE.md",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    record = collect_baseline(samples=args.samples, skip_slow=args.skip_slow)

    if args.no_write:
        print(json.dumps(record, indent=2))
        return 0

    append_jsonl(record)
    BASELINE_MD.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_MD.write_text(render_markdown(record), encoding="utf-8")
    print(f"Baseline written to {BASELINE_JSONL} and {BASELINE_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
