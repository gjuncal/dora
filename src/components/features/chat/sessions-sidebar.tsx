"use client";

import { useEffect, useState } from "react";
import { MessageSquarePlus, ChevronLeft, ChevronRight, Trash2 } from "@/components/ui/pixel-icon";
import { EmptyState } from "@/components/ui/empty-state";
import { useChatContext } from "@/lib/context/chat-context";
import { deleteSession } from "@/lib/cli/sessions";
import type { ChatSession } from "@/lib/types";

function groupSessions(sessions: ChatSession[]): Record<string, ChatSession[]> {
  const now = Date.now();
  const day = 86400000;
  const groups: Record<string, ChatSession[]> = {
    Today: [],
    Yesterday: [],
    "This Week": [],
    Older: [],
  };
  for (const s of sessions) {
    const age = now - s.updatedAt * 1000;
    if (age < day) groups["Today"].push(s);
    else if (age < 2 * day) groups["Yesterday"].push(s);
    else if (age < 7 * day) groups["This Week"].push(s);
    else groups["Older"].push(s);
  }
  return groups;
}

const ROLE_LABELS: Record<string, string> = {
  matue: "Matue",
  developer: "Dev",
  "material-scientist": "Sci",
  "project-manager": "PM",
};

export function SessionsSidebar() {
  const { sessions, currentSessionId, newChat, loadSession, loadSessions } =
    useChatContext() ?? {};
  const [collapsed, setCollapsed] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    loadSessions?.();
  }, [loadSessions]);

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    setDeletingId(id);
    await deleteSession(id);
    await loadSessions?.();
    setDeletingId(null);
    if (currentSessionId === id) {
      newChat?.();
    }
  };

  if (collapsed) {
    return (
      <div className="hidden w-10 flex-col items-center gap-2 border-r border-border bg-sidebar py-3 md:flex">
        <button
          onClick={() => setCollapsed(false)}
          className="p-1 rounded-none hover:bg-accent text-muted-foreground hover:text-foreground transition-none"
          title="Show sessions"
        >
          <ChevronRight className="w-4 h-4" />
        </button>
      </div>
    );
  }

  const groups = groupSessions(sessions ?? []);

  return (
    <div className="hidden w-56 min-w-56 flex-col border-r border-border bg-sidebar md:flex">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-border">
        <button
          onClick={() => newChat?.()}
          className="flex items-center gap-1.5 text-xs font-medium text-foreground hover:text-primary transition-none"
        >
          <MessageSquarePlus className="w-4 h-4" />
          New Chat
        </button>
        <button
          onClick={() => setCollapsed(true)}
          className="p-1 rounded-none hover:bg-accent text-muted-foreground hover:text-foreground transition-none"
          title="Collapse"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
      </div>

      {/* Session list */}
      <div className="flex-1 overflow-y-auto py-1">
        {Object.entries(groups).map(([group, items]) => {
          if (items.length === 0) return null;
          return (
            <div key={group}>
              <div className="px-3 py-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                {group}
              </div>
              {items.map((session) => {
                const isActive = session.id === currentSessionId;
                return (
                  <div
                    key={session.id}
                    onClick={() => loadSession?.(session.id)}
                    className={`group flex items-start gap-2 px-3 py-2 cursor-pointer rounded-none mx-1 transition-none ${
                      isActive
                        ? "bg-accent text-accent-foreground"
                        : "hover:bg-accent/50 text-foreground"
                    }`}
                  >
                    <div className="flex-1 min-w-0">
                      <div className="text-xs truncate leading-tight font-medium">
                        {session.title}
                      </div>
                      <div className="flex items-center gap-1 mt-0.5">
                        <span className="text-xs text-muted-foreground bg-muted px-1 rounded-none">
                          {ROLE_LABELS[session.role] ?? session.role}
                        </span>
                      </div>
                    </div>
                    <button
                      onClick={(e) => handleDelete(e, session.id)}
                      disabled={deletingId === session.id}
                      className="opacity-0 group-hover:opacity-100 p-0.5 rounded-none hover:text-destructive transition-none shrink-0 mt-0.5"
                      title="Delete session"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                );
              })}
            </div>
          );
        })}
        {(sessions?.length ?? 0) === 0 && (
          <EmptyState icon="message" title="no chats yet" hint="Start a new conversation!" />
        )}
      </div>
    </div>
  );
}
