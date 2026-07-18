import { execTool } from "@/lib/cli/executor";

export type CloudProviderName = "openrouter" | "gemini";

export interface ProviderTestResult {
  provider: string;
  model?: string;
  configured: boolean;
  success: boolean;
  latency_ms?: number;
  failure_code?: string;
  failure_reason?: string;
}

export async function testProvider(provider: CloudProviderName): Promise<ProviderTestResult> {
  const result = await execTool<ProviderTestResult>({
    bin: "picoclaw",
    args: ["providers", "test", "--provider", provider],
    parseJson: true,
  });

  if (!result.success || !result.data) {
    return {
      provider,
      configured: false,
      success: false,
      failure_code: "sidecar_error",
      failure_reason: result.error ?? "provider test failed",
    };
  }

  return result.data;
}
