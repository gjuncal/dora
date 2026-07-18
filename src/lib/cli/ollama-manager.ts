import { Command, type Child } from "@tauri-apps/plugin-shell";

const OLLAMA_BASE = "http://localhost:11434";

/** Models required for Dora to function. */
export const REQUIRED_MODELS = [
  { name: "gemma4:e4b", description: "Modelo principal (chat, ciencia, PM)", size: "~3-5 GB" },
  { name: "fredrezones55/qwen3.5-opus:4b", description: "Modelo developer (codigo)", size: "~2-3 GB" },
  { name: "gemma3:1b", description: "Otimizador de prompts (compacto)", size: "~600 MB" },
];

let ollamaProcess: Child | null = null;

/** Fetch with manual timeout (compatible with all WebView2 versions). */
async function fetchWithTimeout(url: string, timeoutMs: number, init?: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/** Check if Ollama API is reachable. Uses picoclaw as primary, HTTP as fallback. */
export async function isOllamaRunning(): Promise<boolean> {
  // Primary: picoclaw status (already tested in production, bypasses WebView fetch issues)
  try {
    const cmd = Command.sidecar("binaries/picoclaw", ["status"]);
    const out = await cmd.execute();
    if (out.code === 0 && out.stdout.trim()) {
      const data = JSON.parse(out.stdout) as { ollama?: string };
      return data.ollama === "online";
    }
  } catch {
    // fall through to direct HTTP
  }

  // Fallback: direct HTTP check (no AbortSignal.timeout — use manual AbortController)
  try {
    const res = await fetchWithTimeout(`${OLLAMA_BASE}/api/version`, 3000);
    return res.ok;
  } catch {
    return false;
  }
}

/** Start the bundled Ollama sidecar as a background process. */
export async function startOllama(): Promise<{ started: boolean; error?: string }> {
  if (await isOllamaRunning()) return { started: true };

  try {
    const command = Command.sidecar("binaries/ollama", ["serve"]);
    let stderrLog = "";

    command.stderr.on("data", (line) => {
      stderrLog += line + "\n";
      console.warn("[ollama] stderr:", line);
    });

    command.on("error", (err) => {
      console.error("[ollama] process error:", err);
    });

    ollamaProcess = await command.spawn();

    // Wait up to 30 seconds for Ollama to become ready
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      if (await isOllamaRunning()) return { started: true };
    }

    return {
      started: false,
      error: stderrLog.trim() || "Ollama nao respondeu em 30 segundos",
    };
  } catch (err) {
    return { started: false, error: String(err) };
  }
}

/** Stop the Ollama sidecar process if we started it. */
export async function stopOllama(): Promise<void> {
  if (ollamaProcess) {
    try {
      await ollamaProcess.kill();
    } catch {
      // Process may have already exited
    }
    ollamaProcess = null;
  }
}

export interface GpuAccelStatus {
  /** false until the first successful /api/ps response. */
  checked: boolean;
  /** true if at least one currently loaded model has part of it in VRAM. */
  accelerated: boolean;
  loadedModels: Array<{ name: string; sizeVramBytes: number; sizeBytes: number }>;
}

let gpuStatusCache: { status: GpuAccelStatus; timestamp: number } | null = null;
const GPU_STATUS_TTL_MS = 15000;

/**
 * Inspect currently-loaded Ollama models via /api/ps to see if any of them
 * are actually running with GPU acceleration (size_vram > 0). Returns
 * `checked: false` when no model is loaded yet or Ollama is unreachable --
 * that is NOT the same as "CPU-only", it just means we don't know yet.
 */
export async function checkGpuAcceleration(forceRefresh = false): Promise<GpuAccelStatus> {
  const now = Date.now();
  if (!forceRefresh && gpuStatusCache && now - gpuStatusCache.timestamp < GPU_STATUS_TTL_MS) {
    return gpuStatusCache.status;
  }

  let status: GpuAccelStatus = { checked: false, accelerated: false, loadedModels: [] };
  try {
    const res = await fetchWithTimeout(`${OLLAMA_BASE}/api/ps`, 4000);
    if (res.ok) {
      const data = (await res.json()) as { models?: Array<{ name: string; size_vram?: number; size?: number }> };
      const loadedModels = (data.models ?? []).map((m) => ({
        name: m.name,
        sizeVramBytes: m.size_vram ?? 0,
        sizeBytes: m.size ?? 0,
      }));
      status = {
        checked: loadedModels.length > 0,
        accelerated: loadedModels.some((m) => m.sizeVramBytes > 0),
        loadedModels,
      };
    }
  } catch {
    // Ollama unreachable -- leave status as "not checked".
  }

  gpuStatusCache = { status, timestamp: now };
  return status;
}

/** List locally installed Ollama models. */
export async function listModels(): Promise<string[]> {
  try {
    const res = await fetchWithTimeout(`${OLLAMA_BASE}/api/tags`, 5000);
    if (!res.ok) return [];
    const data = await res.json() as { models?: { name: string }[] };
    return (data.models ?? []).map((m) => m.name);
  } catch {
    return [];
  }
}

/** Check which required models are missing. */
export async function getMissingModels(): Promise<typeof REQUIRED_MODELS> {
  const installed = await listModels();
  return REQUIRED_MODELS.filter((req) => {
    const reqBase = req.name.split(":")[0];
    return !installed.some((m) => m.startsWith(reqBase));
  });
}

export interface PullProgress {
  status: string;
  digest?: string;
  total?: number;
  completed?: number;
  /** 0-100 percentage for this layer */
  percent: number;
}

/**
 * Pull a model from Ollama registry with streaming progress.
 * Uses the bundled Ollama sidecar CLI to bypass WebView2 streaming fetch issues.
 */
export async function pullModel(
  model: string,
  onProgress: (progress: PullProgress) => void,
): Promise<{ success: boolean; error?: string }> {
  try {
    const command = Command.sidecar("binaries/ollama", ["pull", model]);
    let lastError = "";

    const parseProgress = (line: string) => {
      if (!line.trim()) return;
      const percentMatch = line.match(/(\d+)%/);
      const percent = percentMatch ? parseInt(percentMatch[1], 10) : 0;
      onProgress({ status: line.trim(), percent });
    };

    command.stdout.on("data", parseProgress);
    command.stderr.on("data", parseProgress);
    command.on("error", (err) => { lastError = String(err); });

    const result = await new Promise<{ code: number; stderr: string }>((resolve) => {
      let stderrBuf = "";
      command.stderr.on("data", (line) => { stderrBuf += line + "\n"; });
      command.on("close", (payload) => {
        resolve({ code: payload.code ?? 1, stderr: stderrBuf });
      });
      command.spawn();
    });

    if (result.code === 0) {
      onProgress({ status: "success", percent: 100 });
      return { success: true };
    }
    return {
      success: false,
      error: lastError || result.stderr.trim() || `Exit code ${result.code}`,
    };
  } catch (err) {
    return { success: false, error: String(err) };
  }
}
