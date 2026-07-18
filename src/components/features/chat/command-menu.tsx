"use client";

import { cn } from "@/lib/utils";
import type { SlashCommand } from "@/lib/commands";

interface CommandMenuProps {
  commands: SlashCommand[];
  activeIndex: number;
  onSelect: (command: SlashCommand) => void;
  onHover: (index: number) => void;
}

/**
 * Autocomplete popover for slash commands (WP-40). Purely presentational: the
 * input-bar owns open/filter/keyboard state and feeds this the filtered list.
 * Anchored ABOVE the textarea in the WP-34 pixel aesthetic.
 */
export function CommandMenu({ commands, activeIndex, onSelect, onHover }: CommandMenuProps) {
  if (commands.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Comandos"
      className="absolute bottom-full left-0 z-30 mb-2 w-full max-w-md overflow-hidden border-2 border-border bg-popover text-popover-foreground shadow-pixel"
    >
      <div className="border-b-2 border-border/70 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        Comandos
      </div>
      <ul className="max-h-72 overflow-y-auto py-1">
        {commands.map((command, index) => (
          <li key={command.name}>
            <button
              type="button"
              role="option"
              aria-selected={index === activeIndex}
              // Use onMouseDown so selection fires before the textarea blurs.
              onMouseDown={(e) => {
                e.preventDefault();
                onSelect(command);
              }}
              onMouseEnter={() => onHover(index)}
              className={cn(
                "flex w-full flex-col items-start gap-0.5 px-3 py-1.5 text-left text-sm transition-none",
                index === activeIndex ? "bg-accent/20 text-foreground" : "text-foreground/90"
              )}
            >
              <span className="flex items-baseline gap-1.5">
                <span className="font-bold">/{command.name}</span>
                {command.argHint && (
                  <span className="text-xs text-muted-foreground">{command.argHint}</span>
                )}
              </span>
              <span className="text-xs text-muted-foreground">{command.description}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
