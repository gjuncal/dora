import { execTool } from "./executor";

export interface HistoryEntry {
  timestamp: number;
  role: string;
  user: string;
  assistant: string;
}

/**
 * List chat history entries for a role.
 */
export async function listHistory(
  role?: string,
  limit: number = 50
): Promise<HistoryEntry[]> {
  const args = ["history", "list", "--limit", String(limit), "--json"];
  if (role) args.push("--role", role);

  const result = await execTool<HistoryEntry[]>({ bin: "picoclaw", args });
  return result.success && result.data ? result.data : [];
}

/**
 * Clear chat history for a role (or all).
 */
export async function clearHistory(
  role?: string
): Promise<{ success: boolean; error?: string }> {
  const args = ["history", "clear"];
  if (role) args.push("--role", role);
  args.push("--json");

  const result = await execTool({ bin: "picoclaw", args });
  return { success: result.success, error: result.error ?? undefined };
}
