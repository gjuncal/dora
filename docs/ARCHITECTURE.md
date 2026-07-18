# Dora — Architecture

Dora is a Tauri desktop app: a thin Rust shell around a Next.js (static-export)
frontend, which talks to a set of Python sidecar processes for everything that
needs real computation — LLM orchestration, web scraping, RAG, materials
science, and fine-tuning.

```mermaid
flowchart TB
    subgraph Desktop["Tauri Desktop App"]
        UI["Next.js frontend (static export)<br/>src/"]
        Shell["Rust shell<br/>src-tauri/ (tauri_plugin_shell/fs/dialog)"]
        UI <-->|spawn + stdout JSON| Shell
    end

    Shell -->|Command.sidecar| Picoclaw["picoclaw (Python, PyInstaller)<br/>chat, tasks, routing, safety, telemetry"]
    Shell -->|Command.sidecar| Ollama["ollama serve<br/>local LLM runtime"]
    Shell -->|Command.sidecar| Others["sourceclaw / minirag / sciclaw /<br/>tuneclaw / gogcli / vja / bibmatrix"]

    Picoclaw -->|/api/chat| Ollama
    Picoclaw -->|HTTPS| Cloud["OpenRouter / Gemini / Codex<br/>(MAX mode, opt-in cloud escalation)"]
    Picoclaw -->|canned JSON, no network| Demo["demo_assets/canned_responses.json<br/>(fallback when Ollama is unreachable)"]

    Gateway["dora_gateway.py + dora_worker.py<br/>SQLite job queue"] -.->|independent async task runner| Picoclaw
```

## Layers

**Rust shell (`src-tauri/`)** — deliberately thin (~25 lines across `main.rs`/`lib.rs`).
It registers three Tauri plugins (`shell`, `fs`, `dialog`) and nothing else; all
product logic lives in the frontend and the Python sidecars. The frontend talks
to sidecars by spawning them as child processes (`@tauri-apps/plugin-shell`'s
`Command.sidecar`) and reading newline-delimited JSON from stdout — see
`src/lib/cli/executor.ts`.

**Frontend (`src/`)** — Next.js with `output: "export"`: the packaged app ships
static HTML/JS, there is no Node server at runtime. React state drives which
sidecar commands get spawned; `src/lib/hooks/use-chat.ts` is the main chat
orchestrator, `src/lib/cli/ollama-manager.ts` handles detecting/starting/pulling
Ollama models, and `src/components/features/setup/first-run-wizard.tsx` is the
first-run onboarding flow (branding, Ollama setup, model downloads).

**picoclaw (`scripts/picoclaw.py` + `scripts/picoclaw_core/`)** — the main
agent sidecar, compiled to a standalone binary via PyInstaller
(`build_sidecars/picoclaw.spec`). Responsibilities:
- **Chat & tool-calling loop** (`chat()`): builds the message history per role
  (system prompts in `agent/prompts/*.md`), runs a bounded tool-call loop, and
  routes the completion request to a provider.
- **Provider abstraction** (`picoclaw_core/providers/`): `OllamaProvider`,
  `OpenRouterProvider`, `GeminiProvider`, plus a `ProviderRegistry` — a shared
  `complete(ProviderRequest) -> ProviderResponse` contract so callers don't care
  which backend answered.
- **Routing** (`picoclaw_core/routing/`): tiered model selection (local tiers
  A/B/C on Ollama, cloud tiers D/E opt-in via "MAX mode"), cost estimation,
  provider cooldowns/failover.
- **Safety** (`picoclaw_core/safety/`): permission profiles and tool-call
  classification — every tool invocation is checked against a policy before it
  runs.
- **Orchestration** (`picoclaw_core/orchestration/`): sub-turn handling,
  a lightweight multi-agent "swarm" mode, and hook/skill loading (see
  `agent/skills/*/SKILL.md`).
- **Telemetry & memory** (`picoclaw_core/telemetry/`, `.../memory/`): structured
  event logging and context-window compression.
- **Demo mode**: when Ollama is unreachable (`urllib.error.URLError`) and no
  cloud key is configured, `_demo_mode_response()` answers from a small set of
  real, pre-recorded Ollama responses (`demo_assets/canned_responses.json`)
  instead of hard-erroring — this is what lets a downloaded build work with
  zero setup. See the demo-mode note in `scripts/picoclaw.py` near
  `_ollama_provider`.

**Job queue (`scripts/dora_gateway.py`, `dora_worker.py`, `dora_core/`)** — a
separate, SQLite-backed async job system (jobs, nodes, approvals, checkpointed
multi-step tasks) for longer-running or distributed work, independent of the
interactive chat path.

**Other sidecars**:
- `sourceclaw.py` (`scripts/sourceclaw_core/`) — regulatory/news feed scraping
  with an explicit domain allowlist and SSRF/robots.txt/rate-limit protections
  (`agent/sources/feeds.yaml`).
- `minirag.py` — chunking, embedding, and vector search over ingested documents
  (RAG for materials-science literature).
- `sciclaw` (`scripts/sciclaw_core/`) — materials-science tooling: tested
  parsers for Quantum ESPRESSO and LAMMPS output (against realistic synthetic
  fixtures, `tests/fixtures/qe/`, since no real QE tutorial output was
  available in this environment), plus an immutable, hash-chained provenance
  store and a calculation state machine (`provenance.py`, `calcdb.py`) for
  traceable computational results. `dpdispatcher_stub.py` is, as its name
  says, a **local simulator** for cluster job submission — there is no real
  Slurm/SSH connector yet.
- `tuneclaw.py` — LoRA/QLoRA fine-tuning CLI, with hardware detection
  (GPU/VRAM, disk space) to recommend a feasible training config.
- `bibmatrix.py`, `gogcli.py`, `vja_client.py` — smaller integrations
  (bibliography matching, calendar/task sync).

## Why this build never dead-ends

A cloned/downloaded copy of this repo ships with **no API keys and no bundled
model weights** (see `.env.example`). Two things keep the app usable anyway:

1. `first-run-wizard.tsx` detects whether Ollama is running and can pull
   `gemma4:e2b` (a small, free model) on the spot.
2. If the user skips that step, `picoclaw.py`'s demo-mode fallback answers a
   handful of real, pre-recorded prompts instead of erroring — enough to see
   the actual chat flow working before deciding whether to install Ollama for
   unlimited live inference.
