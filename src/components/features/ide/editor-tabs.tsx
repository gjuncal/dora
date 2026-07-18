"use client";

import { X, FileText } from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";

function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

interface EditorTabsProps {
  tabs: string[];
  activeTab: string | null;
  dirtyPaths: Set<string>;
  flashedTab?: string | null;
  onSelect: (path: string) => void;
  onClose: (path: string) => void;
}

export function EditorTabs({ tabs, activeTab, dirtyPaths, flashedTab, onSelect, onClose }: EditorTabsProps) {
  if (tabs.length === 0) return null;

  return (
    <div className="flex shrink-0 overflow-x-auto border-b-2 border-border bg-muted">
      {tabs.map((path) => {
        const isActive = path === activeTab;
        const isDirty = dirtyPaths.has(path);
        return (
          <div
            key={path}
            role="tab"
            aria-selected={isActive}
            tabIndex={0}
            title={path}
            onClick={() => onSelect(path)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onSelect(path);
            }}
            className={cn(
              "group flex shrink-0 cursor-pointer items-center gap-1.5 border-2 border-b-0 border-transparent px-3 py-1.5 text-xs",
              isActive
                ? "-mb-0.5 border-border bg-card text-foreground"
                : "text-muted-foreground hover:bg-card/60 hover:text-foreground",
              flashedTab === path && "animate-pixel-blink"
            )}
          >
            <FileText className="h-3.5 w-3.5 shrink-0" />
            <span className="max-w-[140px] truncate">{basename(path)}</span>
            {isDirty && <span className="h-2 w-2 shrink-0 bg-status-warning" title="Alteracoes nao salvas" />}
            <button
              type="button"
              aria-label={`Fechar ${basename(path)}`}
              onClick={(e) => {
                e.stopPropagation();
                onClose(path);
              }}
              className="ml-0.5 shrink-0 rounded-none p-0.5 opacity-60 hover:bg-destructive/10 hover:text-destructive hover:opacity-100"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
