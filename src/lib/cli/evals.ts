import { execTool } from "@/lib/cli/executor";

export interface EvalBaselineSummary {
  total: number;
  passed: number;
  failed: number;
  pass_rate: number;
  baseline?: {
    created_at?: string;
    mode?: string;
    models?: string[];
    estimated_cost_usd?: number;
  };
  report?: {
    written: boolean;
    path: string;
    size_bytes: number;
  };
  cases_path?: string;
  results?: Array<{
    id: string;
    passed: boolean;
    failures: string[];
  }>;
  error?: string;
}

export async function runEvalBaseline(
  casesPath = "agent/evals/routing_offline_baseline.jsonl",
  outputPath = "docs/EVAL_BASELINE.md"
) {
  const result = await execTool<EvalBaselineSummary>({
    bin: "picoclaw",
    args: ["eval", "baseline", "--cases", casesPath, "--output", outputPath, "--mode", "offline"],
    parseJson: true,
  });

  if (!result.success || !result.data || result.data.error) {
    return {
      success: false,
      data: result.data,
      error: result.data?.error ?? result.error ?? "Eval baseline failed",
    };
  }

  return { success: true, data: result.data, error: null };
}
