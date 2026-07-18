"use client";

import { cn } from "@/lib/utils";
import { useToolStatus } from "@/lib/hooks/use-tool-status";
import { useLowResourceMode } from "@/lib/hooks/use-low-resource-mode";
import { useGpuStatus } from "@/lib/hooks/use-gpu-status";

const STATUS_BAR_TOOLS = ["picoclaw", "himalaya", "vja", "gogcli", "minirag", "dpdispatcher"];

export function StatusBar() {
  const { tools, offlineMode, offlineReason, buildFreshness } = useToolStatus();
  const { enabled: lowResourceEnabled, loading: lowResourceLoading, toggling: lowResourceToggling, toggle: toggleLowResource } =
    useLowResourceMode();
  const gpuStatus = useGpuStatus();

  const barTools =
    tools.length > 0
      ? tools.filter((t) => STATUS_BAR_TOOLS.includes(t.name))
      : STATUS_BAR_TOOLS.map((name) => ({ name, status: "offline" as const }));

  return (
    <footer className="flex h-10 items-center justify-between border-t-2 border-border bg-background px-5 text-xs text-muted-foreground sm:px-6">
      <div className="hidden items-center gap-5 md:flex">
        {barTools.map((tool) => (
          <div key={tool.name} className="flex items-center gap-2">
            <span
              className={cn(
                "h-3 w-3 rounded-none",
                tool.status === "online" && "bg-[hsl(var(--status-online))]",
                tool.status === "offline" && "bg-[hsl(var(--status-offline))]",
                tool.status === "warning" && "bg-[hsl(var(--status-warning))] animate-pulse-gentle"
              )}
            />
            <span>{tool.name}</span>
          </div>
        ))}
      </div>

      <div className="flex items-center gap-4 sm:gap-5">
        <span
          className={cn("font-semibold lowercase", offlineMode ? "text-[hsl(var(--status-warning))]" : "text-[hsl(var(--status-online))]")}
        >
          {offlineMode ? "Offline" : "Online"}
        </span>
        {offlineReason && (
          <span className="hidden max-w-[280px] truncate text-xs text-muted-foreground lg:inline" title={offlineReason}>
            {offlineReason}
          </span>
        )}
        {buildFreshness === "stale" && (
          <span
            className="rounded-none border border-[hsl(var(--status-warning))] px-2 py-0.5 text-xs font-semibold lowercase text-[hsl(var(--status-warning))]"
            title="The picoclaw sidecar was built from different source than this app. Run: npm run rebuild"
          >
            binario desatualizado
          </span>
        )}
        {gpuStatus.mismatch && (
          <span
            className="rounded-none border border-[hsl(var(--status-warning))] px-2 py-0.5 text-xs font-semibold lowercase text-[hsl(var(--status-warning))] animate-pulse-gentle"
            title="Uma GPU dedicada foi detectada mas a IA local esta rodando em CPU -- a instalacao do Ollama pode estar corrompida (ex.: auto-update interrompido). Reinstale o Ollama em ollama.com/download."
          >
            IA local em CPU
          </span>
        )}
        {!lowResourceLoading && (
          <button
            type="button"
            onClick={toggleLowResource}
            disabled={lowResourceToggling}
            className={cn(
              "rounded-none border px-2 py-0.5 text-xs font-semibold lowercase transition-none disabled:opacity-60",
              lowResourceEnabled
                ? "border-[hsl(var(--status-warning))] text-[hsl(var(--status-warning))]"
                : "border-border text-muted-foreground hover:text-foreground"
            )}
            title={
              lowResourceEnabled
                ? "Modo de baixo recurso ativo: todos os roles usam o modelo pequeno enquanto simulacoes locais rodam. Clique para desligar."
                : "Ativar modo de baixo recurso (troca todos os roles pelo modelo pequeno, util durante simulacoes locais pesadas)."
            }
          >
            {lowResourceEnabled ? "modo eco (ativo)" : "modo eco"}
          </button>
        )}
        <span className="text-xs lowercase text-muted-foreground">dora local v0.1.0-beta</span>
      </div>
    </footer>
  );
}
