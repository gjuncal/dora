"use client";

import { cn } from "@/lib/utils";
import { FileClock, CheckCircle2 } from "@/components/ui/pixel-icon";
import { EmptyState } from "@/components/ui/empty-state";
import type { EmailDraft } from "@/lib/cli/drafts";

interface DraftsPanelProps {
  drafts: EmailDraft[];
}

/**
 * Read-only view of agent-created email drafts (WP-13). There is no send button here on
 * purpose: sending only happens through the chat approval flow (email_send needs_approval),
 * so this panel cannot become a way to bypass that gate.
 */
export function DraftsPanel({ drafts }: DraftsPanelProps) {
  if (drafts.length === 0) {
    return (
      <EmptyState
        icon="mail"
        title="no email drafts yet"
        hint="The agent creates one via email_draft before it can send anything."
      />
    );
  }

  return (
    <div className="space-y-2">
      {drafts.map((draft) => (
        <div key={draft.id} className="rounded-none border border-border/60 bg-card/60 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                {draft.status === "sent" ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-[hsl(var(--status-online))]" />
                ) : (
                  <FileClock className="h-4 w-4 shrink-0 text-primary" />
                )}
                <span className="truncate text-sm font-medium text-foreground">{draft.subject || "(No subject)"}</span>
              </div>
              <p className="mt-1 truncate text-xs text-muted-foreground">To: {draft.to}</p>
            </div>
            <span
              className={cn(
                "shrink-0 rounded px-2 py-0.5 text-xs uppercase",
                draft.status === "sent" ? "bg-[hsl(var(--status-online))]/10 text-[hsl(var(--status-online))]" : "bg-primary/10 text-primary"
              )}
            >
              {draft.status}
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}
