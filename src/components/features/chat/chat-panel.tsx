"use client";

import { useRef, useEffect } from "react";
import { MessageBubble } from "./message-bubble";
import { AgentThinking } from "./agent-thinking";
import type { Message } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ChatPanelProps {
  messages: Message[];
  isLoading: boolean;
  loopStatus?: {
    iteration: number;
    maxIterations: number;
    currentTool?: string;
    provider?: "picoclaw" | "codex" | "openrouter" | "gemini" | "cloud";
    external?: boolean;
    agentMode?: string;
    swarmPhase?: string;
    swarmAgent?: string;
  } | null;
  className?: string;
  onApproveTool?: (approvalId: string) => void;
  onDenyTool?: (approvalId: string) => void;
  onApproveEscalation?: () => void;
  onDenyEscalation?: () => void;
}

export function ChatPanel({ messages, isLoading, loopStatus, className, onApproveTool, onDenyTool, onApproveEscalation, onDenyEscalation }: ChatPanelProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

  const lastMsg = messages[messages.length - 1];
  const showThinking = isLoading && (
    !lastMsg ||
    lastMsg.role === "user" ||
    (lastMsg.role === "assistant" && lastMsg.isStreaming && !lastMsg.content)
  );

  return (
    <div className={cn("relative flex-1 space-y-4 overflow-y-auto px-4 py-6", className)}>
      {messages.length === 0 && (
        <div className="flex h-full flex-col items-center justify-center space-y-3 text-center text-muted-foreground">
          <div className="flex h-16 w-16 items-center justify-center border border-primary bg-background shadow-[4px_4px_0_hsl(var(--primary)/0.45)]">
            <img src="/brand/toneclaw-logo.png" alt="dora" className="pixelated h-14 w-14 object-contain" />
          </div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">dora</h2>
          <p className="max-w-md text-sm">
            Material Scientist - Developer - Project Manager
          </p>
          <p className="max-w-sm text-xs">
            Ask me about molecular simulations, code reviews, or task planning.
          </p>
        </div>
      )}

      {messages.map((msg) => {
        if (msg.isHidden) return null;
        if (msg.role === "assistant" && msg.isStreaming && !msg.content) return null;
        return (
          <MessageBubble
            key={msg.id}
            message={msg}
            onApproveTool={onApproveTool}
            onDenyTool={onDenyTool}
            onApproveEscalation={onApproveEscalation}
            onDenyEscalation={onDenyEscalation}
          />
        );
      })}

      {showThinking && (
        <AgentThinking
          iteration={loopStatus?.iteration}
          maxIterations={loopStatus?.maxIterations}
          currentTool={loopStatus?.currentTool}
          provider={loopStatus?.provider}
          external={loopStatus?.external}
          agentMode={loopStatus?.agentMode}
          swarmPhase={loopStatus?.swarmPhase}
          swarmAgent={loopStatus?.swarmAgent}
        />
      )}

      <div ref={bottomRef} />
    </div>
  );
}
