"use client";

import { cn } from "@/lib/utils";
import { Mail, MailOpen, Paperclip } from "@/components/ui/pixel-icon";
import type { Email } from "@/lib/types";

interface EmailListProps {
  emails: Email[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export function EmailList({ emails, selectedId, onSelect }: EmailListProps) {
  return (
    <div className="space-y-0.5">
      {emails.map((email) => (
        <button
          key={email.id}
          onClick={() => onSelect(email.id)}
          className={cn(
            "w-full text-left px-3 py-2.5 rounded-none transition-none flex gap-3 items-start",
            selectedId === email.id
              ? "bg-primary/10"
              : "hover:bg-muted",
            !email.isRead && "bg-accent/5"
          )}
        >
          {email.isRead ? (
            <MailOpen className="w-4 h-4 text-muted-foreground mt-0.5 shrink-0" />
          ) : (
            <Mail className="w-4 h-4 text-primary mt-0.5 shrink-0" />
          )}
          <div className="min-w-0 flex-1">
            <div className="flex justify-between items-center">
              <span className={cn("text-sm truncate", !email.isRead && "font-semibold")}>{email.from}</span>
              <span className="text-xs text-muted-foreground shrink-0 ml-2">{email.date}</span>
            </div>
            <p className={cn("text-sm truncate", !email.isRead ? "text-foreground" : "text-muted-foreground")}>
              {email.subject}
            </p>
            <div className="flex items-center gap-1">
              <p className="text-xs text-muted-foreground truncate">{email.preview}</p>
              {email.hasAttachments && <Paperclip className="w-3 h-3 text-muted-foreground shrink-0" />}
            </div>
          </div>
        </button>
      ))}
    </div>
  );
}
