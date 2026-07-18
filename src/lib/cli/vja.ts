import { execTool } from "./executor";
import type { IntegrationStatus, Task, Project } from "@/lib/types";

const BIN = process.env.VJA_BIN || "vja";

interface VjaEnvelope<T> extends IntegrationStatus {
  ok: boolean;
  data: T;
}

function toStatus<T>(result: { success: boolean; data: VjaEnvelope<T> | null; error: string | null }): IntegrationStatus {
  if (!result.success || !result.data) {
    return {
      configured: false,
      reachable: false,
      error: result.error ?? "Vikunja command failed",
      message: result.error ?? "Vikunja command failed",
      source: "vikunja",
    };
  }
  return {
    configured: !!result.data.configured,
    reachable: !!result.data.reachable,
    message: result.data.message,
    error: result.data.error,
    source: result.data.source,
  };
}

export async function getVjaStatus(): Promise<IntegrationStatus> {
  const result = await execTool<VjaEnvelope<{ api_url?: string; version?: string }>>({
    bin: BIN,
    args: ["status"],
  });
  return toStatus(result);
}

export async function listTasks(projectId?: number): Promise<Task[]> {
  const args = ["ls", "--json"];
  if (projectId) args.push("--project", String(projectId));

  const result = await execTool<VjaEnvelope<any[]>>({ bin: BIN, args });
  if (!result.success || !result.data?.ok || !Array.isArray(result.data.data)) return [];

  return result.data.data.map((t: any) => ({
    id: t.id,
    title: t.title,
    description: t.description || "",
    done: t.done || false,
    priority: t.priority || 0,
    dueDate: t.due_date,
    projectId: t.project_id,
    labels: (t.labels || []).map((l: any) => l.title || l),
    bucketId: t.bucket_id,
  }));
}

export async function createTask(
  title: string,
  projectId: number,
  priority = 0,
  options?: { description?: string; dueDate?: string }
): Promise<boolean> {
  const args = ["add", title, "--project", String(projectId), "--priority", String(priority)];
  if (options?.description) args.push("--description", options.description);
  if (options?.dueDate) args.push("--due", options.dueDate);
  const result = await execTool<VjaEnvelope<unknown>>({
    bin: BIN,
    args,
    parseJson: true,
  });
  return result.success && !!result.data?.ok;
}

export async function completeTask(taskId: number): Promise<boolean> {
  const result = await execTool<VjaEnvelope<unknown>>({
    bin: BIN,
    args: ["done", String(taskId)],
    parseJson: true,
  });
  return result.success && !!result.data?.ok;
}

export interface TaskUpdateInput {
  title?: string;
  priority?: number;
  description?: string;
  dueDate?: string;
  done?: boolean;
}

/** WP-14: single-task update (title/priority/description/due date/done). For batch updates
 * with a full-preview approval (e.g. "postpone every task in project X by a week"), use the
 * agent's task_update tool instead, which goes through picoclaw's approval flow. */
export async function updateTask(taskId: number, updates: TaskUpdateInput): Promise<boolean> {
  const args = ["update", String(taskId)];
  if (updates.title !== undefined) args.push("--title", updates.title);
  if (updates.priority !== undefined) args.push("--priority", String(updates.priority));
  if (updates.description !== undefined) args.push("--description", updates.description);
  if (updates.dueDate !== undefined) args.push("--due", updates.dueDate);
  if (updates.done !== undefined) args.push("--done", updates.done ? "true" : "false");

  const result = await execTool<VjaEnvelope<unknown>>({ bin: BIN, args, parseJson: true });
  return result.success && !!result.data?.ok;
}

export async function listProjects(): Promise<Project[]> {
  const result = await execTool<VjaEnvelope<any[]>>({ bin: BIN, args: ["projects", "--json"] });
  if (!result.success || !result.data?.ok || !Array.isArray(result.data.data)) return [];
  return result.data.data.map((p: any) => ({ id: p.id, title: p.title, description: p.description || "" }));
}
