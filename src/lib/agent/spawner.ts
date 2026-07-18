import { execTool } from "@/lib/cli/executor";

interface SpawnOptions {
  agentRole: string;
  task: string;
  model?: string;
  timeoutSeconds?: number;
  failureReason?: string;
  conversationSummary?: string;
}

/**
 * Spawn an OpenClaw sub-agent for complex tasks.
 * This calls `picoclaw` with the sessions_spawn command.
 * Falls back to direct Ollama if PicoClaw is not running.
 */
export async function spawnSubAgent(options: SpawnOptions): Promise<{ runId: string; result?: string }> {
  const {
    agentRole,
    task,
    model,
    timeoutSeconds = 300,
    failureReason,
    conversationSummary,
  } = options;

  const result = await execTool<any>({
    bin: "picoclaw",
    args: [
      "subagents", "spawn",
      "--agent", agentRole,
      "--task", task,
      ...(model ? ["--model", model] : []),
      ...(failureReason ? ["--failure-reason", failureReason] : []),
      ...(conversationSummary ? ["--conversation-summary", conversationSummary] : []),
      "--timeout", String(timeoutSeconds),
      "--json",
    ],
  });

  if (result.success && result.data && typeof result.data === "object") {
    const runId = typeof result.data.run_id === "string" && result.data.run_id.trim()
      ? result.data.run_id
      : "";
    const runResult = typeof result.data.result === "string" ? result.data.result : undefined;
    if (runId) {
      return { runId, result: runResult };
    }
    return {
      runId: "invalid_contract",
      result: "Invalid response contract from picoclaw subagents spawn",
    };
  }

  return { runId: "failed", result: result.error || "Failed to spawn sub-agent" };
}
