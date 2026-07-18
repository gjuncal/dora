"use client";

import { useMemo } from "react";
import {
  AlertTriangle,
  ChartLine,
  CheckCircle2,
  Clock3,
  Code2,
  File,
  FileDiff,
  FolderOpen,
  Table2,
  XCircle,
  type IconComponent,
} from "@/components/ui/pixel-icon";
import type { Message, Artifact } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ArtifactPanelProps {
  messages: Message[];
  className?: string;
}

const TYPE_META: Record<Artifact["type"], { label: string; icon: IconComponent; tone: string }> = {
  file: { label: "Arquivo", icon: File, tone: "text-role-scientist" },
  chart: { label: "Grafico", icon: ChartLine, tone: "text-[hsl(var(--status-online))]" },
  table: { label: "Tabela", icon: Table2, tone: "text-role-pm" },
  diff: { label: "Diff", icon: FileDiff, tone: "text-role-developer" },
  code: { label: "Codigo", icon: Code2, tone: "text-role-developer" },
};

const STATUS_META = {
  ready: {
    label: "Verificado",
    icon: CheckCircle2,
    className: "border-[hsl(var(--status-online))]/35 bg-[hsl(var(--status-online))]/10 text-[hsl(var(--status-online))]",
  },
  pending: {
    label: "Rodando",
    icon: Clock3,
    className: "border-[hsl(var(--status-warning))]/35 bg-[hsl(var(--status-warning))]/10 text-[hsl(var(--status-warning))]",
  },
  failed: {
    label: "Falhou",
    icon: XCircle,
    className: "border-destructive/35 bg-destructive/10 text-destructive",
  },
};

function collectArtifacts(messages: Message[]): Artifact[] {
  const byId = new Map<string, Artifact>();
  for (const msg of messages) {
    for (const artifact of msg.artifacts ?? []) {
      const key = artifact.id || `${artifact.type}:${artifact.title}:${artifact.path ?? ""}:${artifact.createdAt}`;
      byId.set(key, artifact);
    }
  }
  return Array.from(byId.values()).sort((a, b) => b.createdAt - a.createdAt);
}

function latestAgentRunMeta(messages: Message[]): { iterations: number; tier: number; model: string } | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (
      m.role === "assistant" &&
      typeof m.agentIterations === "number" &&
      typeof m.agentTier === "number" &&
      typeof m.agentModel === "string" &&
      m.agentModel.trim()
    ) {
      return { iterations: m.agentIterations, tier: m.agentTier, model: m.agentModel };
    }
  }
  return null;
}

function shortPath(path: string): string {
  const normalized = path.replace(/\\/g, "/");
  const parts = normalized.split("/").filter(Boolean);
  if (parts.length <= 3) return path;
  return `.../${parts.slice(-3).join("/")}`;
}

export function ArtifactPanel({ messages, className }: ArtifactPanelProps) {
  const artifacts = useMemo(() => collectArtifacts(messages), [messages]);
  const ready = useMemo(() => artifacts.filter((a) => (a.status ?? "ready") === "ready"), [artifacts]);
  const pending = useMemo(() => artifacts.filter((a) => a.status === "pending"), [artifacts]);
  const failed = useMemo(() => artifacts.filter((a) => a.status === "failed"), [artifacts]);
  const runMeta = useMemo(() => latestAgentRunMeta(messages), [messages]);

  return (
    <aside
      className={cn(
        "flex h-full w-full flex-col overflow-hidden border-l border-border/70 bg-background/95",
        className
      )}
      aria-label="Artifacts panel"
    >
      <div className="border-b border-border/70 px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold tracking-wide">Artefatos</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {artifacts.length === 0
                ? "0 itens verificados"
            : `${ready.length} ok - ${pending.length} rodando - ${failed.length} falhas`}
            </p>
          </div>
          {artifacts.length > 0 && (
            <span className="rounded-none border border-border bg-muted/40 px-2 py-1 text-xs tabular-nums text-muted-foreground">
              {artifacts.length}
            </span>
          )}
        </div>
        {runMeta && (
          <p className="mt-2 truncate text-xs text-muted-foreground">
            {runMeta.iterations} iteracoes - Tier {runMeta.tier} - {runMeta.model}
          </p>
        )}
      </div>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
        {artifacts.length === 0 && (
          <div className="flex min-h-36 flex-col justify-center rounded-none border border-dashed border-border bg-muted/25 px-4 py-5 text-center">
            <File className="mx-auto mb-2 h-5 w-5 text-muted-foreground" />
            <p className="text-xs font-medium text-foreground">Nada verificado ainda</p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              Quando uma ferramenta realmente criar arquivo, diff, tabela ou saida, ele aparece aqui com status.
            </p>
          </div>
        )}

        {artifacts.map((artifact) => {
          const typeMeta = TYPE_META[artifact.type] ?? TYPE_META.file;
          const TypeIcon = typeMeta.icon;
          const status = artifact.status ?? "ready";
          const statusMeta = STATUS_META[status];
          const StatusIcon = statusMeta.icon;

          return (
            <article
              key={artifact.id}
              className={cn(
                "rounded-none border bg-card/85 p-3 shadow-[2px_2px_0_hsl(var(--primary)/0.16)]",
                status === "failed" ? "border-destructive/35" : "border-border/70",
                status === "pending" && "opacity-90"
              )}
            >
              <div className="flex items-start gap-2.5">
                <div className={cn("mt-0.5 rounded-none border p-1.5", statusMeta.className)}>
                  <StatusIcon className="h-3.5 w-3.5" />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex min-w-0 items-center gap-1.5 text-xs uppercase tracking-wide">
                    <TypeIcon className={cn("h-3.5 w-3.5 shrink-0", typeMeta.tone)} />
                    <span className={cn("shrink-0", typeMeta.tone)}>{typeMeta.label}</span>
                    <span className="text-muted-foreground">-</span>
                    <span className={cn("shrink-0", statusMeta.className, "border-0 bg-transparent p-0")}>
                      {statusMeta.label}
                    </span>
                    {artifact.sourceTool && (
                      <>
                        <span className="text-muted-foreground">-</span>
                        <span className="truncate text-muted-foreground">{artifact.sourceTool}</span>
                      </>
                    )}
                  </div>

                  <h3 className="truncate text-xs font-semibold text-foreground">{artifact.title}</h3>
                  {artifact.path && (
                    <p className="mt-1 truncate font-mono text-xs text-muted-foreground" title={artifact.path}>
                      {shortPath(artifact.path)}
                    </p>
                  )}
                  {artifact.error && (
                    <p className="mt-1 line-clamp-2 text-xs leading-snug text-destructive/85">
                      <AlertTriangle className="mr-1 inline h-3 w-3 align-[-2px]" />
                      {artifact.error}
                    </p>
                  )}
                </div>

                {artifact.path && status !== "failed" && (
                  <button
                    type="button"
                    onClick={async () => {
                      const { open } = await import("@tauri-apps/plugin-shell");
                      await open(artifact.path!);
                    }}
                    className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-none border border-border text-muted-foreground transition-none hover:bg-accent hover:text-foreground"
                    title="Abrir arquivo"
                    aria-label="Abrir arquivo"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>

              {artifact.content && (
                <pre className="mt-2 max-h-44 overflow-auto rounded-none border border-border/70 bg-muted/25 p-2 text-xs leading-relaxed text-foreground/85 whitespace-pre-wrap break-words">
                  {artifact.content}
                </pre>
              )}
            </article>
          );
        })}
      </div>
    </aside>
  );
}
