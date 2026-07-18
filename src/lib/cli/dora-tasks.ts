import { execTool } from "./executor";
import { doraTaskFromRaw, type DoraTask } from "@/lib/dora/tasks";

interface TaskEnvelope {
  ok: boolean;
  task?: Record<string, unknown>;
  events?: Record<string, unknown>[];
  tasks?: Record<string, unknown>[];
  error?: string;
}

async function callTaskCommand(args: string[]): Promise<TaskEnvelope> {
  const result = await execTool<TaskEnvelope>({ bin: "picoclaw", args, parseJson: true });
  if (!result.success || !result.data) {
    return { ok: false, error: result.error ?? "picoclaw task command failed" };
  }
  return result.data;
}

export interface CreateTaskOptions {
  project?: string;
  role?: string;
  profile?: string;
}

/** Create a draft DoraTask (WP-05/WP-07). Call planTask() next to attach steps. */
export async function createTask(goal: string, options: CreateTaskOptions = {}): Promise<DoraTask | null> {
  const args = ["task-create", "--goal", goal];
  if (options.project) args.push("--project", options.project);
  if (options.role) args.push("--role", options.role);
  if (options.profile) args.push("--profile", options.profile);
  const envelope = await callTaskCommand(args);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}

export interface PlanStepInput {
  description: string;
  tool?: string;
  tool_args?: Record<string, unknown>;
}

/** Attach steps to a draft task. Pass `steps` for a manual plan, or omit to use the LLM planner. */
export async function planTask(taskId: string, steps?: PlanStepInput[]): Promise<{ task: DoraTask | null; error?: string }> {
  const args = ["task-plan", taskId];
  if (steps) args.push("--steps-json", JSON.stringify(steps));
  const envelope = await callTaskCommand(args);
  return { task: envelope.task ? doraTaskFromRaw(envelope.task) : null, error: envelope.error };
}

export async function runTask(taskId: string): Promise<DoraTask | null> {
  const envelope = await callTaskCommand(["task-run", taskId]);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}

export async function resumeTask(taskId: string): Promise<DoraTask | null> {
  const envelope = await callTaskCommand(["task-resume", taskId]);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}

export interface TaskStatusResult {
  task: DoraTask | null;
  events: Record<string, unknown>[];
}

export async function getTaskStatus(taskId: string): Promise<TaskStatusResult> {
  const envelope = await callTaskCommand(["task-status", taskId]);
  return { task: envelope.task ? doraTaskFromRaw(envelope.task) : null, events: envelope.events ?? [] };
}

export interface ListTasksOptions {
  status?: string;
  project?: string;
  limit?: number;
}

export async function listTasks(options: ListTasksOptions = {}): Promise<DoraTask[]> {
  const args = ["task-list"];
  if (options.status) args.push("--status", options.status);
  if (options.project) args.push("--project", options.project);
  if (options.limit) args.push("--limit", String(options.limit));
  const envelope = await callTaskCommand(args);
  return (envelope.tasks ?? []).map(doraTaskFromRaw);
}

export async function cancelTask(taskId: string, reason?: string): Promise<DoraTask | null> {
  const args = ["task-cancel", taskId];
  if (reason) args.push("--reason", reason);
  const envelope = await callTaskCommand(args);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}

export async function approveTaskStep(taskId: string, approvalId: string, reason?: string): Promise<DoraTask | null> {
  const args = ["task-approve", taskId, approvalId];
  if (reason) args.push("--reason", reason);
  const envelope = await callTaskCommand(args);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}

export async function denyTaskStep(taskId: string, approvalId: string, reason?: string): Promise<DoraTask | null> {
  const args = ["task-deny", taskId, approvalId];
  if (reason) args.push("--reason", reason);
  const envelope = await callTaskCommand(args);
  return envelope.task ? doraTaskFromRaw(envelope.task) : null;
}
