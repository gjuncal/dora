import { execTool } from "@/lib/cli/executor";
import type { ChatSession } from "@/lib/types";

export async function listSessions(
  role?: string,
  limit = 20
): Promise<ChatSession[]> {
  const args = ["sessions", "list", "--limit", String(limit)];
  if (role) args.push("--role", role);
  const result = await execTool<
    Array<{
      id: string;
      title: string;
      role: string;
      created_at: number;
      updated_at: number;
    }>
  >({ bin: "picoclaw", args, parseJson: true });
  if (!result.success || !result.data) return [];
  return result.data.map((s) => ({
    id: s.id,
    title: s.title,
    role: s.role,
    createdAt: s.created_at,
    updatedAt: s.updated_at,
  }));
}

export async function createSession(
  role: string,
  title = ""
): Promise<ChatSession | null> {
  const args = ["sessions", "create", "--role", role];
  if (title) args.push("--title", title);
  const result = await execTool<{
    id: string;
    title: string;
    role: string;
    created_at: number;
    updated_at: number;
  }>({ bin: "picoclaw", args, parseJson: true });
  if (!result.success || !result.data) return null;
  const s = result.data;
  return {
    id: s.id,
    title: s.title,
    role: s.role,
    createdAt: s.created_at,
    updatedAt: s.updated_at,
  };
}

export async function getSession(
  sessionId: string
): Promise<{
  turns: Array<{
    timestamp: number;
    user: string;
    assistant: string;
    tool_calls?: Array<{
      tool: string;
      args?: Record<string, unknown>;
      result?: unknown;
      success?: boolean;
    }>;
  }>;
} | null> {
  const result = await execTool<{
    turns: Array<{
      timestamp: number;
      user: string;
      assistant: string;
      tool_calls?: Array<{
        tool: string;
        args?: Record<string, unknown>;
        result?: unknown;
        success?: boolean;
      }>;
    }>;
  }>({
    bin: "picoclaw",
    args: ["sessions", "get", "--id", sessionId],
    parseJson: true,
  });
  return result.success && result.data ? result.data : null;
}

export async function deleteSession(sessionId: string): Promise<boolean> {
  const result = await execTool({
    bin: "picoclaw",
    args: ["sessions", "delete", "--id", sessionId],
  });
  return result.success;
}

export async function getSessionsStats(): Promise<{
  total_sessions: number;
  by_role: Record<string, number>;
  last_activity: number | null;
} | null> {
  const result = await execTool<{
    total_sessions: number;
    by_role: Record<string, number>;
    last_activity: number | null;
  }>({
    bin: "picoclaw",
    args: ["sessions", "stats"],
    parseJson: true,
  });
  return result.success && result.data ? result.data : null;
}
