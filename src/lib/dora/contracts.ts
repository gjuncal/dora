export const DORA_CONTRACT_VERSION = "1.0" as const;

export type DoraJobSource = "desktop" | "telegram" | "automation" | "gateway" | "worker";
export type DoraJobStatus = "queued" | "awaiting_approval" | "running" | "completed" | "failed" | "canceled";
export type DoraNodeRole = "local" | "gateway" | "worker" | "cloud";
export type DoraNodeStatus = "online" | "offline" | "busy" | "unknown";
export type DoraRouteTarget = "local" | "gateway" | "worker" | "cloud" | "queue";
export type DoraApprovalStatus = "pending" | "approved" | "denied" | "expired";

export interface DoraJob {
  id: string;
  version: typeof DORA_CONTRACT_VERSION;
  input: string;
  source: DoraJobSource;
  intent: string;
  role: string;
  status: DoraJobStatus;
  requiredCapabilities: string[];
  approvalPolicy: string;
  preferredNode: string;
  fallbacks: string[];
  metadata: Record<string, unknown>;
  createdAt: number;
}

export interface DoraEvent<TPayload extends Record<string, unknown> = Record<string, unknown>> {
  id: string;
  version: typeof DORA_CONTRACT_VERSION;
  jobId: string;
  type: string;
  timestamp: number;
  source: string;
  payload: TPayload;
}

export interface DoraApproval {
  id: string;
  version: typeof DORA_CONTRACT_VERSION;
  jobId: string;
  action: string;
  params: Record<string, unknown>;
  status: DoraApprovalStatus;
  reason?: string;
  requestedAt: number;
  expiresAt: number;
  source: string;
}

export interface DoraNode {
  nodeId: string;
  role: DoraNodeRole;
  capabilities: string[];
  status: DoraNodeStatus;
  label: string;
  lastHeartbeat: number;
  metadata: Record<string, unknown>;
}

export interface DoraRouterDecision {
  jobId: string;
  target: DoraRouteTarget;
  nodeId: string;
  decisionReason: string;
  requiredApprovals: string[];
  fallbacks: string[];
  estimatedCostUsd: number;
}

export interface DoraResult {
  jobId: string;
  success: boolean;
  response: string;
  events: DoraEvent[];
  error?: string;
  provider?: string;
  model?: string;
}

function randomId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
  }
  return `${prefix}_${Math.random().toString(16).slice(2, 14)}`;
}

export function createDoraJob(input: string, options: Partial<Omit<DoraJob, "input" | "version">> = {}): DoraJob {
  if (!input.trim()) {
    throw new Error("DoraJob input is required");
  }
  return {
    id: options.id ?? randomId("job"),
    version: DORA_CONTRACT_VERSION,
    input,
    source: options.source ?? "desktop",
    intent: options.intent ?? "chat",
    role: options.role ?? "developer",
    status: options.status ?? "queued",
    requiredCapabilities: options.requiredCapabilities ?? [],
    approvalPolicy: options.approvalPolicy ?? "auto",
    preferredNode: options.preferredNode ?? "",
    fallbacks: options.fallbacks ?? [],
    metadata: options.metadata ?? {},
    createdAt: options.createdAt ?? Date.now(),
  };
}

export function picoclawChunkToDoraEvent(
  chunk: Record<string, unknown>,
  jobId: string
): DoraEvent {
  const type = typeof chunk.type === "string" ? chunk.type : "response" in chunk ? "final" : "message";
  return {
    id: randomId("evt"),
    version: DORA_CONTRACT_VERSION,
    jobId,
    type,
    timestamp: Date.now(),
    source: "picoclaw",
    payload: chunk,
  };
}
