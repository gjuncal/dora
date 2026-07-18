"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TaskStatusBadge, StepStatusBadge } from "./task-status-badge";
import type { DoraTask } from "@/lib/dora/tasks";

const TERMINAL_STATUSES = new Set(["completed", "failed", "canceled"]);

interface TaskDetailProps {
  task: DoraTask;
  events: Record<string, unknown>[];
  onPlan: (taskId: string) => Promise<unknown>;
  /** Runs or resumes the task -- resume_task() is an alias for run_task() on the backend
   * (both just continue from the persisted checkpoint), so one handler covers both buttons. */
  onRun: (taskId: string) => Promise<unknown>;
  onCancel: (taskId: string, reason?: string) => Promise<unknown>;
  onApprove: (taskId: string, approvalId: string) => Promise<unknown>;
  onDeny: (taskId: string, approvalId: string, reason?: string) => Promise<unknown>;
}

function eventSummary(event: Record<string, unknown>): string {
  const type = String(event.type ?? "event");
  const payload = (event.payload && typeof event.payload === "object" ? event.payload : {}) as Record<string, unknown>;
  const bits = Object.entries(payload)
    .filter(([key]) => key !== "result")
    .map(([key, value]) => `${key}=${typeof value === "string" ? value : JSON.stringify(value)}`)
    .join(" ");
  return `${type}${bits ? " - " + bits : ""}`;
}

export function TaskDetail({ task, events, onPlan, onRun, onCancel, onApprove, onDeny }: TaskDetailProps) {
  const [busy, setBusy] = useState(false);

  async function guarded(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
    } finally {
      setBusy(false);
    }
  }

  const isTerminal = TERMINAL_STATUSES.has(task.status);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-base">{task.goal}</CardTitle>
            <TaskStatusBadge status={task.status} />
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span>project: {task.project}</span>
            <span>role: {task.role}</span>
            <span>profile: {task.permissionProfile}</span>
            <span>id: {task.id}</span>
          </div>

          <div className="flex flex-wrap gap-2">
            {task.status === "draft" && (
              <Button size="sm" disabled={busy} onClick={() => guarded(() => onPlan(task.id))}>
                Plan (auto)
              </Button>
            )}
            {(task.status === "planned" || task.status === "blocked") && (
              <Button size="sm" disabled={busy} onClick={() => guarded(() => onRun(task.id))}>
                {task.status === "blocked" ? "Resume" : "Run"}
              </Button>
            )}
            {!isTerminal && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => guarded(() => onCancel(task.id))}>
                Cancel
              </Button>
            )}
          </div>

          {task.metadata?.planning_error ? (
            <p className="text-xs text-destructive">Planning failed: {String(task.metadata.planning_error)}</p>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Steps</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {task.steps.length === 0 && <p className="text-sm text-muted-foreground">No plan yet.</p>}
          {task.steps.map((step, index) => (
            <div key={step.id} className="rounded-none border border-border/60 bg-card/60 px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-foreground">
                  {index + 1}. {step.description}
                </p>
                <StepStatusBadge status={step.status} />
              </div>
              {step.tool && <p className="mt-1 text-xs text-muted-foreground">tool: {step.tool}</p>}
              {step.error && <p className="mt-1 text-xs text-destructive">{step.error}</p>}
              {step.result && (
                <pre className="mt-2 max-h-40 overflow-auto rounded-none border border-border/60 bg-background/60 p-2 text-xs">
                  {JSON.stringify(step.result, null, 2)}
                </pre>
              )}
              {step.status === "awaiting_approval" && step.approvalId && (
                <div className="mt-2 flex gap-2">
                  <Button
                    size="sm"
                    disabled={busy}
                    onClick={() => guarded(() => onApprove(task.id, step.approvalId!))}
                  >
                    Approve
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => guarded(() => onDeny(task.id, step.approvalId!))}
                  >
                    Deny
                  </Button>
                </div>
              )}
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Timeline</CardTitle>
        </CardHeader>
        <CardContent>
          {events.length === 0 ? (
            <p className="text-sm text-muted-foreground">No events yet.</p>
          ) : (
            <ul className="space-y-1 text-xs text-muted-foreground">
              {events.map((event, index) => (
                <li key={index} className="truncate font-mono">
                  {eventSummary(event)}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
