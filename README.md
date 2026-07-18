<div align="center">
  <img src="public/brand/toneclaw-logo.png" alt="Dora logo" width="96" height="96" />

  # Dora

  **A local-first AI workspace** — chat, RAG over scientific literature, web
  scraping, and LoRA fine-tuning, wrapped in a Rust/Tauri desktop app.

  <!--
    TODO: replace with a real screenshot or GIF of the app running.
    `npm run dev` (or `npx tauri dev`) from this repo, then capture the chat
    view and/or the first-run wizard.
  -->
  <p><em>Screenshot / GIF coming soon — see the note in this section.</em></p>
</div>

---

## What this is

Dora started as a personal desktop assistant: local LLM chat (via
[Ollama](https://ollama.com)), a materials-science research assistant with
RAG over scientific literature, regulatory-feed web scraping, and a
fine-tuning pipeline to specialize small open models on your own data. This
repository is a **curated, source-available snapshot** of that project,
published to demonstrate the engineering behind it — Rust, Python, TypeScript,
applied ML, and a bit of computational physics — not as an actively maintained
open-source product. See [License](#license).

## Download

Prebuilt Windows installers are published under
**[Releases](https://github.com/gjuncal/dora/releases)**. The build runs out
of the box with **no setup required** — see
[Demo Mode](#demo-mode-no-setup-required) below.

> The installer is unsigned, so Windows SmartScreen will warn on first launch
> ("Windows protected your PC"). Click **More info → Run anyway**. This is
> expected for an unsigned indie build, not a sign anything is wrong.

## Demo Mode (no setup required)

A fresh clone/download ships with **no API keys and no bundled model
weights** (see [`.env.example`](.env.example)) — that's intentional, real keys
never leave the private working repo. Two things keep the app fully usable
anyway:

1. On first run, Dora detects whether [Ollama](https://ollama.com) is
   installed and can pull a small free model (`gemma4:e2b`) on the spot for
   unlimited live inference.
2. If you skip that step, the chat still works: a handful of **real,
   pre-recorded responses** (`demo_assets/canned_responses.json`) answer a
   few example prompts (materials science, RAG, Python) so you can see the
   actual chat flow end-to-end before deciding whether to install Ollama.

The detection lives in
[`src/lib/cli/ollama-manager.ts`](src/lib/cli/ollama-manager.ts); the
fallback lives in
[`scripts/picoclaw.py`](scripts/picoclaw.py) (`_demo_mode_response`, next to
`_ollama_provider`). Full write-up in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#why-this-build-never-dead-ends).

## What it demonstrates, by discipline

| Discipline | Where | What |
|---|---|---|
| **Rust / Tauri** | [`src-tauri/`](src-tauri/) | Desktop shell, sidecar process management, native packaging (NSIS installer) |
| **Web scraping** | [`scripts/sourceclaw_core/`](scripts/sourceclaw_core/), [`scripts/sourceclaw.py`](scripts/sourceclaw.py) | Regulatory/news feed ingestion with an explicit domain allowlist and SSRF/robots.txt/rate-limit protections — [`agent/sources/feeds.yaml`](agent/sources/feeds.yaml) |
| **Agent orchestration (Python)** | [`scripts/picoclaw.py`](scripts/picoclaw.py), [`scripts/picoclaw_core/`](scripts/picoclaw_core/) | Tool-calling loop, tiered model routing, provider abstraction (Ollama/OpenRouter/Gemini), permission-gated tool safety policy |
| **Machine learning / fine-tuning** | [`scripts/tuneclaw.py`](scripts/tuneclaw.py), [`scripts/picoclaw_core/finetune/`](scripts/picoclaw_core/finetune/), [`agent/datasets/`](agent/datasets/) | LoRA/QLoRA fine-tuning CLI with hardware-aware config recommendations; ChatML/ShareGPT dataset generation |
| **RAG** | [`scripts/minirag.py`](scripts/minirag.py) | Chunking, embedding, and vector search over scientific literature |
| **Computational physics / materials science** | [`scripts/sciclaw_core/parsers/`](scripts/sciclaw_core/parsers/) | Tested parsers for Quantum ESPRESSO (`qe_pw.py`) and LAMMPS (`lammps_log.py`) output, against realistic synthetic fixtures ([`tests/fixtures/qe/`](tests/fixtures/qe/)) |
| **Scientific data provenance** | [`scripts/sciclaw_core/provenance.py`](scripts/sciclaw_core/provenance.py), [`scripts/sciclaw_core/calcdb.py`](scripts/sciclaw_core/calcdb.py) | Immutable, hash-chained provenance records and a calculation state machine (`planned → running → converged/failed → analyzed → cited`) for traceable computational results |
| **Data / ML evaluation** | [`agent/evals/`](agent/evals/), [`agent/dora-contracts/`](agent/dora-contracts/) | Evidence-based model selection (36 live API calls across 3 models × 4 roles, quantified pass rates) and versioned event/API contracts |
| **Frontend** | [`src/`](src/) | Next.js (static export) + React 19, Tauri-native desktop UI |

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how these pieces fit
together.

## Running from source

```bash
npm install
npm run dev          # Next.js dev server — UI preview only, no Tauri/sidecars
```

The full desktop app also needs the Python sidecars (`picoclaw`, `sourceclaw`,
`minirag`, …) built and copied into `src-tauri/binaries/` before `tauri dev`
or `tauri build` will actually work — those binaries aren't checked in (see
`build_sidecars/*.spec`, PyInstaller-based):

```bash
npm run rebuild        # build:sidecars (PyInstaller) + copy:sidecars
npx tauri dev           # full desktop app (requires the Rust toolchain)
```

For most people, the prebuilt [installer](#download) is the easier path. For
running the test suite (Python + frontend), see
[`docs/TESTING.md`](docs/TESTING.md).

## License

Source-available for portfolio/demonstration purposes — **not** open-source.
Viewing, running, and modifying for personal/educational/evaluation use is
fine; commercial use and redistribution are not, without permission. See
[`LICENSE`](LICENSE) for the full terms.
