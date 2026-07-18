"use client";

import { Badge } from "@/components/ui/badge";
import type { DoraTaskStatus, DoraTaskStepStatus } from "@/lib/dora/tasks";

const TASK_STATUS_VARIANT: Record<DoraTaskStatus, { variant: "default" | "secondary" | "destructive" | "outline"; label: string }> = {
  draft: { variant: "outline", label: "draft" },
  planned: { variant: "outline", label: "planned" },
  running: { variant: "secondary", label: "running" },
  blocked: { variant: "default", label: "blocked" },
  completed: { variant: "secondary", label: "completed" },
  failed: { variant: "destructive", label: "failed" },
  canceled: { variant: "outline", label: "canceled" },
};

const STEP_STATUS_VARIANT: Record<DoraTaskStepStatus, { variant: "default" | "secondary" | "destructive" | "outline"; label: string }> = {
  pending: { variant: "outline", label: "pending" },
  running: { variant: "secondary", label: "running" },
  awaiting_approval: { variant: "default", label: "awaiting approval" },
  completed: { variant: "secondary", label: "completed" },
  failed: { variant: "destructive", label: "failed" },
  canceled: { variant: "outline", label: "canceled" },
};

export function TaskStatusBadge({ status }: { status: DoraTaskStatus }) {
  const meta = TASK_STATUS_VARIANT[status] ?? { variant: "outline" as const, label: status };
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}

export function StepStatusBadge({ status }: { status: DoraTaskStepStatus }) {
  const meta = STEP_STATUS_VARIANT[status] ?? { variant: "outline" as const, label: status };
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}
