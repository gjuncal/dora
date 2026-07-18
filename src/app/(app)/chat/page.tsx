"use client";

import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { ChatPanel } from "@/components/features/chat/chat-panel";
import { InputBar } from "@/components/features/chat/input-bar";
import { IdeInviteChip } from "@/components/features/chat/ide-invite-chip";
import { SessionsSidebar } from "@/components/features/chat/sessions-sidebar";
import { ArtifactPanel } from "@/components/features/chat/artifact-panel";
import { useChatContext } from "@/lib/context/chat-context";
import { IDE_MODE_AVAILABLE } from "@/lib/commands";
import { toggleLowResourceMode } from "@/lib/cli/low-resource";

export default function ChatPage() {
  const chat = useChatContext();
  const router = useRouter();
  const announcer = useRef<HTMLDivElement>(null);
  const prevAssistantCount = useRef(0);

  const messages = chat?.messages ?? [];

  useEffect(() => {
    const assistantMessages = messages.filter((m) => m.role === "assistant" && !m.isHidden);
    if (assistantMessages.length > prevAssistantCount.current && announcer.current) {
      announcer.current.textContent = "Nova mensagem do assistente";
      // Clear after announcement so the same text can re-trigger
      const t = setTimeout(() => {
        if (announcer.current) announcer.current.textContent = "";
      }, 1000);
      prevAssistantCount.current = assistantMessages.length;
      return () => clearTimeout(t);
    }
    prevAssistantCount.current = assistantMessages.length;
  }, [messages]);

  if (!chat) return null;

  const {
    isLoading,
    loopStatus,
    error,
    activeRole,
    isMax,
    isWebSearchEnabled,
    externalProvider,
    isOpenClawOnboarding,
    assistantMode,
    steering,
    ideSuggestion,
    sendMessage,
    stopAgent,
    setReadOnly,
    disableShellForRun,
    setRole,
    setMax,
    setWebSearchEnabled,
    setExternalProvider,
    runOpenClawCodexOnboard,
    setAssistantMode,
    newChat,
    dismissIdeSuggestion,
    approveToolCall,
    denyToolCall,
    approveEscalation,
    denyEscalation,
    retryLast,
    clearError,
  } = chat;

  const openIde = () => {
    dismissIdeSuggestion();
    if (IDE_MODE_AVAILABLE) {
      router.push("/ide");
    } else {
      // WP-38 not shipped yet: continue the conversation as developer in /chat.
      setRole("developer");
    }
  };

  return (
    <div className="flex h-full overflow-hidden bg-[linear-gradient(hsl(var(--primary)/0.13)_2px,transparent_2px),linear-gradient(90deg,hsl(var(--primary)/0.13)_2px,transparent_2px)] bg-[size:30px_30px]">
      <div ref={announcer} aria-live="polite" aria-atomic="true" className="sr-only" />
      <SessionsSidebar />
      <div className="flex flex-col flex-1 overflow-hidden">
        {error && (
          <div className="mx-4 mt-4 p-3 rounded-none bg-destructive/10 text-destructive text-sm flex items-center justify-between gap-3">
            <span>{error}</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => retryLast()}
                className="rounded border border-destructive/40 px-2 py-1 text-xs hover:bg-destructive/10"
              >
                Retry
              </button>
              <button
                type="button"
                onClick={() => clearError()}
                className="rounded border border-border px-2 py-1 text-xs text-muted-foreground hover:text-foreground"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        <div className="flex min-h-0 flex-1">
          <ChatPanel
            className="min-w-0 flex-1"
            messages={messages}
            isLoading={isLoading}
            loopStatus={loopStatus}
            onApproveTool={approveToolCall}
            onDenyTool={denyToolCall}
            onApproveEscalation={approveEscalation}
            onDenyEscalation={denyEscalation}
          />
          <ArtifactPanel className="hidden xl:block xl:w-84" messages={messages} />
        </div>

        <details className="border-t border-border/70 bg-card/40 px-3 py-2 xl:hidden">
          <summary className="cursor-pointer text-xs font-semibold text-foreground">
            Artifacts ({messages.reduce((count, m) => count + (m.artifacts?.length ?? 0), 0)})
          </summary>
          <div className="mt-2 max-h-80 overflow-auto">
            <ArtifactPanel messages={messages} />
          </div>
        </details>

        {ideSuggestion && (
          <IdeInviteChip
            reason={ideSuggestion.reason}
            onOpen={openIde}
            onDismiss={dismissIdeSuggestion}
          />
        )}

        <InputBar
          onSend={(msg, role, attachments) => sendMessage(msg, role, attachments ? { attachments } : undefined)}
          onRoleChange={setRole as (role: string) => void}
          activeRole={activeRole}
          isLoading={isLoading}
          isMax={isMax}
          onMaxChange={setMax}
          onNewChat={newChat}
          onToggleLowResource={() => { void toggleLowResourceMode(); }}
          onNavigate={(path) => router.push(path)}
          isWebSearchEnabled={isWebSearchEnabled}
          onWebSearchChange={setWebSearchEnabled}
          externalProvider={externalProvider}
          onExternalProviderChange={setExternalProvider}
          isOpenClawOnboarding={isOpenClawOnboarding}
          onOpenClawCodexOnboard={runOpenClawCodexOnboard}
          assistantMode={assistantMode}
          onAssistantModeChange={setAssistantMode}
          onStopAgent={stopAgent}
          onSetReadOnly={setReadOnly}
          onDisableShellForRun={disableShellForRun}
          steering={steering}
        />
      </div>
    </div>
  );
}
