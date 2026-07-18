import { execTool, execToolStream } from "./executor";

export interface TrainParams {
  base: string;
  dataset: string;
  rank?: number;
  lr?: number;
  epochs?: number;
  batchSize?: number;
  outputDir?: string;
  simulate?: boolean;
  rollbackModel?: string;
  skipSafetyGate?: boolean;
}

export interface TrainProgressEvent {
  type: "start" | "progress" | "done" | "error";
  step?: number;
  total_steps?: number;
  loss?: number;
  epoch?: number;
  error?: string;
  [key: string]: unknown;
}

export async function trainLoraStream(
  params: TrainParams,
  onEvent: (event: TrainProgressEvent) => void
): Promise<{ success: boolean; error?: string }> {
  const args = [
    "train",
    "--base", params.base,
    "--dataset", params.dataset,
    "--rank", String(params.rank ?? 16),
    "--lr", String(params.lr ?? 2e-4),
    "--epochs", String(params.epochs ?? 3),
    "--batch-size", String(params.batchSize ?? 2),
  ];
  if (params.outputDir) args.push("--output-dir", params.outputDir);
  if (params.rollbackModel) args.push("--rollback-model", params.rollbackModel);
  if (params.skipSafetyGate) args.push("--skip-safety-gate");
  if (params.simulate) args.push("--simulate");

  const result = await execToolStream(
    { bin: "tuneclaw", args, parseJson: false },
    (line) => {
      try {
        const evt = JSON.parse(line) as TrainProgressEvent;
        onEvent(evt);
      } catch {
        // Ignore non-JSON lines
      }
    },
    (errorLine) => {
      onEvent({ type: "error", error: errorLine });
    }
  );

  if (!result.success) {
    return { success: false, error: result.error ?? "Training failed" };
  }
  return { success: true };
}

export async function exportGguf(
  adapterDir: string,
  output: string,
  quantization = "Q4_K_M"
): Promise<{ success: boolean; output?: string; error?: string }> {
  const result = await execTool<{ output?: string; error?: string }>({
    bin: "tuneclaw",
    args: ["export-gguf", "--adapter-dir", adapterDir, "--output", output, "--quantization", quantization],
  });
  if (!result.success) {
    return { success: false, error: result.error ?? "Export failed" };
  }
  if (result.data?.error) {
    return { success: false, error: result.data.error };
  }
  return { success: true, output: result.data?.output ?? output };
}

export async function tuneclawVersion(): Promise<string | null> {
  const result = await execTool<string>({
    bin: "tuneclaw",
    args: ["--version"],
    parseJson: false,
  });
  if (!result.success) return null;
  return result.raw.trim() || null;
}
