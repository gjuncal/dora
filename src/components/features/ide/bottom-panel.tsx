"use client";

import { forwardRef, useState } from "react";
import { ChevronDown, ChevronRight, TestTube, Search, GitBranch, Terminal } from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";
import { TestsPanel } from "./tests-panel";
import { SearchPanel } from "./search-panel";
import { GitPanel } from "./git-panel";
import type { RunTestsResult } from "@/lib/cli/ide-tools";

type BottomTab = "tests" | "search" | "git" | "output";

const TABS: { id: BottomTab; label: string; icon: typeof TestTube }[] = [
  { id: "tests", label: "testes", icon: TestTube },
  { id: "search", label: "busca", icon: Search },
  { id: "git", label: "git", icon: GitBranch },
  { id: "output", label: "saida", icon: Terminal },
];

interface BottomPanelProps {
  testResult: RunTestsResult | null;
  onTestResult: (result: RunTestsResult | null) => void;
  lastOutput: string;
  onOpenAtLine: (path: string, line: number) => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  activeTab: BottomTab;
  onActiveTabChange: (tab: BottomTab) => void;
}

export const BottomPanel = forwardRef<HTMLInputElement, BottomPanelProps>(function BottomPanel(
  { testResult, onTestResult, lastOutput, onOpenAtLine, collapsed, onToggleCollapsed, activeTab, onActiveTabChange },
  searchInputRef
) {
  return (
    <div
      className={cn(
        "flex shrink-0 flex-col border-t-2 border-border bg-card",
        collapsed ? "h-9" : "h-[240px]"
      )}
    >
      <div className="flex h-9 shrink-0 items-center border-b-2 border-border">
        <button
          type="button"
          onClick={onToggleCollapsed}
          className="flex h-full items-center px-1 text-muted-foreground hover:text-foreground"
          title={collapsed ? "expandir painel" : "colapsar painel"}
        >
          {collapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => {
              onActiveTabChange(tab.id);
              if (collapsed) onToggleCollapsed();
            }}
            className={cn(
              "flex h-full items-center gap-1.5 border-r-2 border-border px-3 text-xs",
              activeTab === tab.id && !collapsed
                ? "bg-muted font-bold text-foreground"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <tab.icon className="h-3.5 w-3.5" />
            {tab.label}
          </button>
        ))}
      </div>
      {!collapsed && (
        <div className="min-h-0 flex-1">
          {activeTab === "tests" && <TestsPanel result={testResult} onResult={onTestResult} />}
          {activeTab === "search" && <SearchPanel ref={searchInputRef} onOpenAtLine={onOpenAtLine} />}
          {activeTab === "git" && <GitPanel />}
          {activeTab === "output" && (
            <div className="h-full overflow-auto p-2 font-mono text-xs whitespace-pre-wrap text-muted-foreground">
              {lastOutput || "Sem saida ainda."}
            </div>
          )}
        </div>
      )}
    </div>
  );
});

export type { BottomTab };
