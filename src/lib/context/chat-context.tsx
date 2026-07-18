"use client";

import { createContext, useContext } from "react";
import { useChat } from "@/lib/hooks/use-chat";
import type { Attachment, Message, ChatSession, PendingToolApproval, CodeAssistantMode, ExternalProvider } from "@/lib/types";

interface ChatContextValue {
  messages: Message[];
  isLoading: boolean;
  activeRole: Message["agentRole"];
  isMax: boolean;
  isWebSearchEnabled: boolean;
  externalProvider: ExternalProvider;
  isOpenClawOnboarding?: boolean;
  assistantMode: CodeAssistantMode;
  error: string | null;
  currentSessionId: string | null;
  sessions: ChatSession[];
  pendingApprovals: PendingToolApproval[];
  ideSuggestion?: { reason: string; at: number } | null;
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
  steering?: {
    readOnly: boolean;
    noShell: boolean;
  };
  sendMessage: (content: string, role: string, options?: { attachments?: Attachment[]; isHidden?: boolean }) => Promise<void>;
  stopAgent: () => Promise<void>;
  /** WP-39 item 5: registers a callback fired after every agent tool-call result. Pass null to unregister. */
  setToolResultObserver: (
    fn: ((action: string, params: Record<string, unknown>, success: boolean, result: unknown) => void) | null
  ) => void;
  setReadOnly: () => Promise<void>;
  disableShellForRun: () => Promise<void>;
  setRole: (role: Message["agentRole"]) => void;
  setMax: (val: boolean) => void;
  setWebSearchEnabled: (val: boolean) => void;
  setExternalProvider: (provider: ExternalProvider) => void;
  runOpenClawCodexOnboard: () => Promise<void>;
  setAssistantMode: (mode: CodeAssistantMode) => void;
  clearChat: () => void;
  newChat: () => void;
  dismissIdeSuggestion: () => void;
  loadSession: (sessionId: string) => Promise<void>;
  loadSessions: () => Promise<void>;
  approveToolCall: (approvalId: string) => Promise<void>;
  denyToolCall: (approvalId: string) => void;
  approveEscalation: () => Promise<void>;
  denyEscalation: () => void;
  retryLast: () => Promise<void>;
  clearError: () => void;
}

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: React.ReactNode }) {
  const chat = useChat();
  return <ChatContext.Provider value={chat}>{children}</ChatContext.Provider>;
}

/**
 * Access chat state from any component inside ChatProvider.
 * Returns null if used outside the provider (safe for header on non-chat pages).
 */
export function useChatContext(): ChatContextValue | null {
  return useContext(ChatContext);
}
