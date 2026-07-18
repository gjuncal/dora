export const DORA_TASK_CONTRACT_VERSION = "2.0" as const;

export type DoraTaskStatus = "draft" | "planned" | "running" | "blocked" | "completed" | "failed" | "canceled";
export type DoraTaskStepStatus = "pending" | "running" | "awaiting_approval" | "completed" | "failed" | "canceled";

export interface DoraTaskStep {
  id: string;
  description: string;
  tool: string;
  toolArgs: Record<string, unknown>;
  status: DoraTaskStepStatus;
  result: Record<string, unknown> | null;
  approvalId: string | null;
  error?: string;
  startedAt: number | null;
  completedAt: number | null;
}

export interface DoraTask {
  id: string;
  version: typeof DORA_TASK_CONTRACT_VERSION;
  goal: string;
  project: string;
  role: string;
  permissionProfile: string;
  status: DoraTaskStatus;
  steps: DoraTaskStep[];
  currentStepIndex: number;
  createdAt: number;
  updatedAt: number;
  metadata: Record<string, unknown>;
}

function randomId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
  }
  return `${prefix}_${Math.random().toString(16).slice(2, 14)}`;
}

export function createDoraTaskStep(
  description: string,
  options: Partial<Omit<DoraTaskStep, "description">> = {}
): DoraTaskStep {
  if (!description.trim()) {
    throw new Error("DoraTaskStep description is required");
  }
  return {
    id: options.id ?? randomId("step"),
    description,
    tool: options.tool ?? "",
    toolArgs: options.toolArgs ?? {},
    status: options.status ?? "pending",
    result: options.result ?? null,
    approvalId: options.approvalId ?? null,
    error: options.error,
    startedAt: options.startedAt ?? null,
    completedAt: options.completedAt ?? null,
  };
}

export function createDoraTask(goal: string, options: Partial<Omit<DoraTask, "goal" | "version">> = {}): DoraTask {
  if (!goal.trim()) {
    throw new Error("DoraTask goal is required");
  }
  return {
    id: options.id ?? randomId("task"),
    version: DORA_TASK_CONTRACT_VERSION,
    goal,
    project: options.project ?? "general",
    role: options.role ?? "developer",
    permissionProfile: options.permissionProfile ?? "dev",
    status: options.status ?? "draft",
    steps: options.steps ?? [],
    currentStepIndex: options.currentStepIndex ?? 0,
    createdAt: options.createdAt ?? Date.now(),
    updatedAt: options.updatedAt ?? Date.now(),
    metadata: options.metadata ?? {},
  };
}

/**
 * Maps the raw snake_case JSON produced by `python scripts/dora_gateway.py task ...`
 * (see scripts/dora_core/tasks.py) into the camelCase shape above. WP-07's UI wrapper
 * is expected to call this on every `task status`/`task list`/`task run` response.
 */
export function doraTaskStepFromRaw(raw: Record<string, unknown>): DoraTaskStep {
  const toolArgs = raw.tool_args;
  const result = raw.result;
  return {
    id: String(raw.id ?? ""),
    description: String(raw.description ?? ""),
    tool: String(raw.tool ?? ""),
    toolArgs: toolArgs && typeof toolArgs === "object" ? (toolArgs as Record<string, unknown>) : {},
    status: (raw.status as DoraTaskStepStatus) ?? "pending",
    result: result && typeof result === "object" ? (result as Record<string, unknown>) : null,
    approvalId: (raw.approval_id as string | null | undefined) ?? null,
    error: typeof raw.error === "string" && raw.error ? raw.error : undefined,
    startedAt: (raw.started_at as number | null | undefined) ?? null,
    completedAt: (raw.completed_at as number | null | undefined) ?? null,
  };
}

export function doraTaskFromRaw(raw: Record<string, unknown>): DoraTask {
  const metadata = raw.metadata;
  return {
    id: String(raw.id ?? ""),
    version: DORA_TASK_CONTRACT_VERSION,
    goal: String(raw.goal ?? ""),
    project: String(raw.project ?? "general"),
    role: String(raw.role ?? "developer"),
    permissionProfile: String(raw.permission_profile ?? "dev"),
    status: (raw.status as DoraTaskStatus) ?? "draft",
    steps: Array.isArray(raw.steps) ? raw.steps.map((s) => doraTaskStepFromRaw(s as Record<string, unknown>)) : [],
    currentStepIndex: Number(raw.current_step_index ?? 0),
    createdAt: Number(raw.created_at ?? 0),
    updatedAt: Number(raw.updated_at ?? 0),
    metadata: metadata && typeof metadata === "object" ? (metadata as Record<string, unknown>) : {},
  };
}
