import { execTool } from "../cli/executor";

// Preserved for backward compatibility with existing callers
export interface MemoryEntry {
  timestamp: number;
  role: string;
  summary: string;
  tags: string[];
}

/**
 * Append a memory entry to ./AGENT.md via picoclaw sidecar.
 * Replaces the broken fs/promises implementation (fs/promises is unavailable
 * in Tauri's static export mode).
 */
export async function appendMemory(entry: MemoryEntry): Promise<void> {
  const text = `[${entry.role}] ${entry.summary} (${entry.tags.join(", ")})`;
  await execTool<{ appended: boolean }>({
    bin: "picoclaw",
    args: ["memory", "append", "--text", text],
  });
}

/**
 * Read merged AGENT.md context from all three tiers (global, project, local).
 * Returns "" if no AGENT.md files exist — graceful degradation.
 */
export async function readTodayMemory(): Promise<string> {
  const result = await execTool<{ content: string }>({
    bin: "picoclaw",
    args: ["memory", "read"],
  });
  return result.data?.content ?? "";
}

/**
 * Append a raw rule string directly to ./AGENT.md under ## Learned Rules.
 */
export async function appendRawRule(text: string): Promise<void> {
  await execTool<{ appended: boolean }>({
    bin: "picoclaw",
    args: ["memory", "append", "--text", text],
  });
}

/**
 * Record a tool execution outcome for cross-session auto-learning.
 *
 * Output is base64-encoded before passing as a CLI argument to avoid
 * Windows command-line length limits and quoting issues with raw tool output
 * (JSON curly braces, backslashes, newlines, etc.).
 *
 * Call this after every dispatchTool() invocation. Fire-and-forget: errors
 * are swallowed by the caller so they never block the chat UX.
 */
export async function recordToolExecution(
  toolAction: string,
  exitCode: number,
  output: string,
  command?: string
): Promise<{ ruleGenerated?: string }> {
  // Encode up to 4000 chars of output; base64 is safe as a single CLI arg on Windows
  const outputB64 = btoa(unescape(encodeURIComponent(output.slice(0, 4000))));
  const result = await execTool<{ rule_generated?: string }>({
    bin: "picoclaw",
    args: [
      "memory", "record-tool",
      "--tool", toolAction,
      "--exit-code", String(exitCode),
      "--output-b64", outputB64,
      ...(command ? ["--command", command] : []),
    ],
  });
  return { ruleGenerated: result.data?.rule_generated ?? undefined };
}
