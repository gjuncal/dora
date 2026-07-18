import { execTool } from "./executor";

export interface OllamaModel {
  name: string;
  size_gb: number;
  quantization: string;
  family: string;
  modified: string;
}

export interface ModelfilePreview {
  modelfile: string;
}

export interface ModelfileCreateResult {
  created: boolean;
  model: string;
  modelfile: string;
  error?: string;
}

export interface DatasetPreview {
  count: number;
  sample: Array<{ timestamp: number; role: string; user: string; assistant: string }>;
  date_range: { from?: string; to?: string };
}

export interface DatasetGenerateResult {
  generated: boolean;
  path: string;
  entries: number;
  size_bytes: number;
  error?: string;
}

export interface HardwareCheckResult {
  gpu: { detected: boolean; name: string; vram_gb: number; cuda: boolean };
  disk_free_gb: number;
  python_torch: boolean;
  tuneclaw_installed: boolean;
  recommendation: string;
  error?: string;
}

export interface ModelfileParams {
  base: string;
  system?: string;
  temperature?: string;
  topK?: string;
  topP?: string;
  repeatPenalty?: string;
  numCtx?: string;
}

export interface DatasetGenerateParams {
  role?: string;
  format?: "sharegpt" | "alpaca" | "chatml" | "jsonl";
  output?: string;
  minTokens?: number;
  maxSamples?: number;
  redactPii?: boolean;
  dedupe?: boolean;
  includeSystem?: boolean;
  systemPrompt?: string;
  includeToolCalls?: boolean;
  conversationsOnly?: boolean;
  approvedOnly?: boolean;
  requireApproved?: boolean;
}

function encodeB64(text: string): string {
  return btoa(unescape(encodeURIComponent(text)));
}

export async function listOllamaModels(): Promise<OllamaModel[]> {
  const result = await execTool<{ models: OllamaModel[] }>({
    bin: "picoclaw",
    args: ["finetune", "models"],
  });
  return result.success && result.data ? result.data.models : [];
}

export async function previewModelfile(params: ModelfileParams): Promise<ModelfilePreview | null> {
  const args = [
    "finetune", "modelfile-preview",
    "--base", params.base,
    "--temperature", params.temperature ?? "1.0",
    "--top-k", params.topK ?? "64",
    "--top-p", params.topP ?? "0.95",
    "--repeat-penalty", params.repeatPenalty ?? "1.1",
    "--num-ctx", params.numCtx ?? "4096",
  ];
  if (params.system) {
    args.push("--system-b64", encodeB64(params.system));
  }
  const result = await execTool<ModelfilePreview>({ bin: "picoclaw", args });
  return result.success && result.data ? result.data : null;
}

export async function createModelfile(
  name: string,
  params: ModelfileParams,
): Promise<ModelfileCreateResult> {
  const args = [
    "finetune", "modelfile-create",
    "--base", params.base,
    "--name", name,
    "--temperature", params.temperature ?? "1.0",
    "--top-k", params.topK ?? "64",
    "--top-p", params.topP ?? "0.95",
    "--repeat-penalty", params.repeatPenalty ?? "1.1",
    "--num-ctx", params.numCtx ?? "4096",
  ];
  if (params.system) {
    args.push("--system-b64", encodeB64(params.system));
  }
  const result = await execTool<ModelfileCreateResult>({ bin: "picoclaw", args });
  if (!result.success) return { created: false, model: name, modelfile: "", error: result.error ?? undefined };
  return result.data ?? { created: false, model: name, modelfile: "", error: "No data" };
}

export async function deleteModelfile(name: string): Promise<{ deleted: boolean; error?: string }> {
  const result = await execTool<{ deleted: boolean }>({
    bin: "picoclaw",
    args: ["finetune", "modelfile-delete", "--name", name],
  });
  if (!result.success) return { deleted: false, error: result.error ?? undefined };
  return result.data ?? { deleted: false, error: "No data" };
}

export async function previewDataset(role?: string, limit = 5): Promise<DatasetPreview> {
  const args = ["finetune", "dataset-preview", "--limit", String(limit)];
  if (role) args.push("--role", role);
  const result = await execTool<DatasetPreview>({ bin: "picoclaw", args });
  return result.success && result.data
    ? result.data
    : { count: 0, sample: [], date_range: {} };
}

export async function generateDataset(params: DatasetGenerateParams): Promise<DatasetGenerateResult> {
  const args = [
    "finetune", "dataset-generate",
    "--format", params.format ?? "sharegpt",
    "--min-tokens", String(params.minTokens ?? 10),
  ];
  if (params.role) args.push("--role", params.role);
  if (params.output) args.push("--output", params.output);
  if (params.maxSamples) args.push("--max-samples", String(params.maxSamples));
  if (params.redactPii) args.push("--redact-pii");
  if (params.dedupe) args.push("--dedupe");
  if (params.includeSystem) args.push("--include-system");
  if (params.conversationsOnly) args.push("--conversations-only");
  if (params.includeToolCalls === false) args.push("--no-tool-calls");
  if (params.approvedOnly) args.push("--approved-only");
  if (params.requireApproved) args.push("--require-approved");
  if (params.systemPrompt) args.push("--system-b64", encodeB64(params.systemPrompt));

  const result = await execTool<DatasetGenerateResult>({ bin: "picoclaw", args });
  if (!result.success) return { generated: false, path: "", entries: 0, size_bytes: 0, error: result.error ?? undefined };
  return result.data ?? { generated: false, path: "", entries: 0, size_bytes: 0, error: "No data" };
}

export async function checkHardware(): Promise<HardwareCheckResult> {
  const result = await execTool<HardwareCheckResult>({
    bin: "picoclaw",
    args: ["finetune", "hardware-check"],
  });
  if (result.success && result.data) return result.data;

  // Robust fallback: attempt to parse JSON from raw output when sidecar emits extra lines.
  if (result.raw) {
    const lines = result.raw
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    for (let i = lines.length - 1; i >= 0; i -= 1) {
      try {
        const parsed = JSON.parse(lines[i]) as HardwareCheckResult;
        if (parsed && typeof parsed === "object" && "gpu" in parsed && "disk_free_gb" in parsed) {
          return parsed;
        }
      } catch {
        // continue scanning previous line
      }
    }
  }

  return {
    gpu: { detected: false, name: "", vram_gb: 0, cuda: false },
    disk_free_gb: 0,
    python_torch: false,
    tuneclaw_installed: false,
    recommendation: "Erro ao verificar hardware.",
    error: result.error ?? result.raw ?? undefined,
  };
}
