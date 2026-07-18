"use client";

interface AgentThinkingProps {
  iteration?: number;
  maxIterations?: number;
  currentTool?: string;
  provider?: "picoclaw" | "codex" | "openrouter" | "gemini" | "cloud";
  external?: boolean;
  agentMode?: string;
  swarmPhase?: string;
  swarmAgent?: string;
}

export function AgentThinking({
  iteration,
  maxIterations,
  currentTool,
  provider,
  external,
  agentMode,
  swarmPhase,
  swarmAgent,
}: AgentThinkingProps) {
  const iterationText =
    iteration && maxIterations ? `Iteracao ${iteration} de ${maxIterations}` : null;
  const toolText = currentTool ? `Executando: ${currentTool}` : null;
  const externalTag = external ? `externo${provider ? `: ${provider}` : ""}` : null;
  const swarmText = agentMode === "swarm-lite"
    ? [swarmPhase ?? "swarm-lite", swarmAgent].filter(Boolean).join(" | ")
    : null;

  return (
    <div className="flex flex-col gap-1 pl-11 animate-fade-up">
      <div className="flex items-center gap-2">
        <div className="flex gap-1">
          <span className="w-1.5 h-1.5 rounded-none bg-primary animate-pixel-blink [animation-delay:0ms]" />
          <span className="w-1.5 h-1.5 rounded-none bg-primary animate-pixel-blink [animation-delay:160ms]" />
          <span className="w-1.5 h-1.5 rounded-none bg-primary animate-pixel-blink [animation-delay:320ms]" />
        </div>
        <span className="text-xs text-muted-foreground">Thinking...</span>
        {externalTag && (
          <span className="rounded-none border border-border/70 px-1 py-0.5 text-xs text-muted-foreground">
            {externalTag}
          </span>
        )}
        {agentMode === "swarm-lite" && (
          <span className="rounded-none border border-border/70 px-1 py-0.5 text-xs text-muted-foreground">
            swarm-lite
          </span>
        )}
      </div>
      {(iterationText || toolText || swarmText) && (
        <span className="text-xs text-muted-foreground/90">
          {[swarmText, iterationText, toolText].filter(Boolean).join(" | ")}
        </span>
      )}
    </div>
  );
}
