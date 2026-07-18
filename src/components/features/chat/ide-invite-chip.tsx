"use client";

import { Code2, X } from "@/components/ui/pixel-icon";

interface IdeInviteChipProps {
  reason?: string;
  onOpen: () => void;
  onDismiss: () => void;
}

/**
 * WP-40 step 4: non-blocking invitation shown above the composer when matue
 * delegates to the developer persona. [abrir] opens the IDE mode (or, until WP-38
 * ships, continues as developer in /chat); [agora nao] dismisses until the next
 * delegation. The stream keeps running because it lives in the ChatProvider.
 */
export function IdeInviteChip({ reason, onOpen, onDismiss }: IdeInviteChipProps) {
  return (
    <div className="mx-3 mb-2 flex items-center gap-3 border-2 border-role-developer/60 bg-role-developer/10 px-3 py-2 text-sm shadow-pixel sm:mx-4">
      <Code2 className="h-4 w-4 shrink-0 text-role-developer" />
      <div className="min-w-0 flex-1">
        <span className="font-semibold">matue delegou para developer</span>
        <span className="text-muted-foreground"> — abrir modo IDE?</span>
        {reason && (
          <span className="block truncate text-xs text-muted-foreground" title={reason}>
            {reason}
          </span>
        )}
      </div>
      <button
        type="button"
        onClick={onOpen}
        className="shrink-0 border-2 border-role-developer bg-role-developer/20 px-2.5 py-1 text-xs font-bold text-role-developer transition-none hover:bg-role-developer/30"
      >
        abrir
      </button>
      <button
        type="button"
        onClick={onDismiss}
        className="shrink-0 border-2 border-border px-2.5 py-1 text-xs font-medium text-muted-foreground transition-none hover:text-foreground"
      >
        agora nao
      </button>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dispensar"
        className="shrink-0 text-muted-foreground hover:text-foreground"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
