"use client";

import { Cloud, Cpu, Laptop, Server } from "@/components/ui/pixel-icon";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { DoraNode } from "@/lib/dora/contracts";
import type { DoraRuntimeStatus } from "@/lib/hooks/use-dora-runtime-status";

const ROLE_ICON = {
  local: Laptop,
  gateway: Server,
  worker: Cpu,
  cloud: Cloud,
} satisfies Record<DoraNode["role"], typeof Laptop>;

function statusLabel(status: DoraNode["status"]) {
  if (status === "online") return "online";
  if (status === "busy") return "ocupado";
  if (status === "offline") return "offline";
  return "nao configurado";
}

export function DoraNodePanel({
  nodes,
  runtimeStatus,
  loading = false,
  error = null,
}: {
  nodes: DoraNode[];
  runtimeStatus?: DoraRuntimeStatus | null;
  loading?: boolean;
  error?: string | null;
}) {
  const counts = runtimeStatus?.jobCounts ?? {};
  const queued = counts.queued ?? runtimeStatus?.queuedJobs.length ?? 0;
  const awaitingApproval = counts.awaiting_approval ?? runtimeStatus?.awaitingApprovalJobs.length ?? 0;
  const running = counts.running ?? 0;
  const failed = counts.failed ?? 0;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <CardTitle className="flex items-center gap-3 text-3xl lowercase">
            <Server className="h-7 w-7 text-primary" />
            dora runtime
          </CardTitle>
          <div className="flex flex-wrap gap-2 text-base lowercase text-muted-foreground">
            <span className="border border-border px-2 py-1">fila {queued}</span>
            <span className="border border-border px-2 py-1">rodando {running}</span>
            <span className="border border-border px-2 py-1">aprovacoes {awaitingApproval}</span>
            <span className="border border-border px-2 py-1">falhas {failed}</span>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {nodes.map((node) => {
            const Icon = ROLE_ICON[node.role];
            return (
              <div key={node.nodeId} className="rounded-none border-2 border-border bg-background/60 p-4">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <Icon className="h-6 w-6 shrink-0 text-primary" />
                    <div className="min-w-0">
                      <p className="truncate text-2xl font-bold lowercase leading-none text-foreground">{node.label}</p>
                      <p className="mt-1 text-lg lowercase leading-none text-primary">{node.role}</p>
                    </div>
                  </div>
                  <span
                    className={cn(
                      "h-3 w-3 shrink-0 rounded-none",
                      node.status === "online" && "bg-[hsl(var(--status-online))]",
                      node.status === "busy" && "bg-[hsl(var(--status-warning))]",
                      node.status === "offline" && "bg-[hsl(var(--status-offline))]",
                      node.status === "unknown" && "bg-muted-foreground"
                    )}
                  />
                </div>
                <p className="mt-4 text-xl lowercase text-muted-foreground">{statusLabel(node.status)}</p>
                <p className="mt-2 line-clamp-2 text-base lowercase text-muted-foreground">
                  {node.capabilities.slice(0, 4).join(" / ")}
                </p>
              </div>
            );
          })}
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-base lowercase text-muted-foreground">
          <span>{loading ? "atualizando runtime" : runtimeStatus?.ok ? "gateway sincronizado" : "gateway local nao conectado"}</span>
          {runtimeStatus?.telegramConfigured && <span>telegram configurado</span>}
          {runtimeStatus?.workerAuthConfigured && <span>worker token ativo</span>}
          {typeof runtimeStatus?.telegramOffset === "number" && <span>telegram offset {runtimeStatus.telegramOffset}</span>}
          {error && <span className="text-[hsl(var(--status-warning))]">{error}</span>}
        </div>
      </CardContent>
    </Card>
  );
}
