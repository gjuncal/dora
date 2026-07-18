"use client";

import { useEffect, useMemo, useState } from "react";
import { execTool } from "@/lib/cli/executor";
import type { DoraApproval, DoraJob, DoraNode, DoraRouterDecision } from "@/lib/dora/contracts";
import { buildLocalDoraNodes } from "@/lib/dora/nodes";
import type { ToolStatus } from "@/lib/hooks/use-tool-status";

type RawDoraNode = Omit<DoraNode, "nodeId" | "lastHeartbeat"> & {
  node_id?: string;
  nodeId?: string;
  last_heartbeat?: number;
  lastHeartbeat?: number;
};

type RawDoraJob = Partial<DoraJob> & {
  required_capabilities?: string[];
  requiredCapabilities?: string[];
  approval_policy?: string;
  approvalPolicy?: string;
  preferred_node?: string;
  preferredNode?: string;
  created_at?: number;
  createdAt?: number;
};

type RawDoraApproval = Partial<DoraApproval> & {
  job_id?: string;
  jobId?: string;
  requested_at?: number;
  requestedAt?: number;
  expires_at?: number;
  expiresAt?: number;
};

type RawDoraDecision = Partial<DoraRouterDecision> & {
  job_id?: string;
  jobId?: string;
  node_id?: string;
  nodeId?: string;
  decision_reason?: string;
  decisionReason?: string;
  required_approvals?: string[];
  requiredApprovals?: string[];
  estimated_cost_usd?: number;
  estimatedCostUsd?: number;
};

export interface DoraRuntimeStatus {
  ok: boolean;
  db: string;
  telegramConfigured: boolean;
  workerAuthConfigured: boolean;
  telegramOffset: number | null;
  jobCounts: Record<string, number>;
  nodes: DoraNode[];
  queuedJobs: DoraJob[];
  awaitingApprovalJobs: DoraJob[];
  pendingApprovals: DoraApproval[];
  lastDecision: DoraRouterDecision | null;
  error?: string;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

function normalizeNode(raw: RawDoraNode): DoraNode | null {
  const nodeId = raw.nodeId ?? raw.node_id;
  if (!nodeId || !raw.role) return null;
  return {
    nodeId,
    role: raw.role,
    capabilities: Array.isArray(raw.capabilities) ? raw.capabilities : [],
    status: raw.status ?? "unknown",
    label: raw.label || nodeId,
    lastHeartbeat: Number(raw.lastHeartbeat ?? raw.last_heartbeat ?? 0),
    metadata: asRecord(raw.metadata),
  };
}

function normalizeJob(raw: RawDoraJob): DoraJob | null {
  if (!raw.id || !raw.input || !raw.source || !raw.intent || !raw.role || !raw.status) return null;
  return {
    id: raw.id,
    version: "1.0",
    input: raw.input,
    source: raw.source,
    intent: raw.intent,
    role: raw.role,
    status: raw.status,
    requiredCapabilities: raw.requiredCapabilities ?? raw.required_capabilities ?? [],
    approvalPolicy: raw.approvalPolicy ?? raw.approval_policy ?? "auto",
    preferredNode: raw.preferredNode ?? raw.preferred_node ?? "",
    fallbacks: raw.fallbacks ?? [],
    metadata: asRecord(raw.metadata),
    createdAt: Number(raw.createdAt ?? raw.created_at ?? Date.now()),
  };
}

function normalizeApproval(raw: RawDoraApproval): DoraApproval | null {
  const jobId = raw.jobId ?? raw.job_id;
  if (!raw.id || !jobId || !raw.action || !raw.status || !raw.source) return null;
  return {
    id: raw.id,
    version: "1.0",
    jobId,
    action: raw.action,
    params: asRecord(raw.params),
    status: raw.status,
    reason: raw.reason,
    requestedAt: Number(raw.requestedAt ?? raw.requested_at ?? 0),
    expiresAt: Number(raw.expiresAt ?? raw.expires_at ?? 0),
    source: raw.source,
  };
}

function normalizeDecision(raw: RawDoraDecision | null | undefined): DoraRouterDecision | null {
  if (!raw) return null;
  const jobId = raw.jobId ?? raw.job_id;
  if (!jobId || !raw.target) return null;
  return {
    jobId,
    target: raw.target,
    nodeId: raw.nodeId ?? raw.node_id ?? "",
    decisionReason: raw.decisionReason ?? raw.decision_reason ?? "",
    requiredApprovals: raw.requiredApprovals ?? raw.required_approvals ?? [],
    fallbacks: raw.fallbacks ?? [],
    estimatedCostUsd: Number(raw.estimatedCostUsd ?? raw.estimated_cost_usd ?? 0),
  };
}

function normalizeRuntimeStatus(raw: Record<string, unknown>): DoraRuntimeStatus {
  const rawNodes = Array.isArray(raw.nodes) ? raw.nodes : [];
  const queuedJobs = Array.isArray(raw.queued_jobs) ? raw.queued_jobs : [];
  const awaitingJobs = Array.isArray(raw.awaiting_approval_jobs) ? raw.awaiting_approval_jobs : [];
  const approvals = Array.isArray(raw.pending_approvals) ? raw.pending_approvals : [];

  return {
    ok: Boolean(raw.ok),
    db: String(raw.db ?? ""),
    telegramConfigured: Boolean(raw.telegram_configured),
    workerAuthConfigured: Boolean(raw.worker_auth_configured),
    telegramOffset: typeof raw.telegram_offset === "number" ? raw.telegram_offset : null,
    jobCounts: asRecord(raw.job_counts) as Record<string, number>,
    nodes: rawNodes.map((node) => normalizeNode(node as RawDoraNode)).filter((node): node is DoraNode => Boolean(node)),
    queuedJobs: queuedJobs.map((job) => normalizeJob(job as RawDoraJob)).filter((job): job is DoraJob => Boolean(job)),
    awaitingApprovalJobs: awaitingJobs.map((job) => normalizeJob(job as RawDoraJob)).filter((job): job is DoraJob => Boolean(job)),
    pendingApprovals: approvals.map((approval) => normalizeApproval(approval as RawDoraApproval)).filter((approval): approval is DoraApproval => Boolean(approval)),
    lastDecision: normalizeDecision(raw.last_decision as RawDoraDecision | null),
    error: typeof raw.error === "string" ? raw.error : undefined,
  };
}

export function useDoraRuntimeStatus(input: {
  tools: ToolStatus[];
  offlineMode: boolean;
  pollMs?: number;
}) {
  const [status, setStatus] = useState<DoraRuntimeStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let canceled = false;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function refresh() {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      const result = await execTool<Record<string, unknown>>({
        bin: "picoclaw",
        args: ["dora-gateway-status"],
        parseJson: true,
      });
      if (canceled) return;
      if (result.success && result.data) {
        const normalized = normalizeRuntimeStatus(result.data);
        if (normalized.ok) {
          setStatus(normalized);
          setError(null);
        } else {
          setStatus(normalized);
          setError(normalized.error ?? "dora gateway status unavailable");
        }
      } else {
        setStatus(null);
        setError(result.error ?? "dora gateway status unavailable");
      }
      setLoading(false);
    }

    refresh();
    timer = setInterval(refresh, input.pollMs ?? 30000);

    return () => {
      canceled = true;
      if (timer) clearInterval(timer);
    };
  }, [input.pollMs]);

  const fallbackNodes = useMemo(
    () =>
      buildLocalDoraNodes({
        tools: input.tools,
        offlineMode: input.offlineMode,
        gatewayOnline: Boolean(status?.ok),
        workerOnline: status?.nodes.some((node) => node.role === "worker" && node.status !== "offline") ?? false,
        cloudConfigured: false,
      }),
    [input.offlineMode, input.tools, status]
  );

  const nodes = status?.nodes.length ? status.nodes : fallbackNodes;

  return { status, nodes, loading, error };
}
