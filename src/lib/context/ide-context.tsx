"use client";

import { createContext, useCallback, useContext, useState } from "react";
import { writeTextFile } from "@tauri-apps/plugin-fs";
import { decideTabAction, extractWrittenPaths, tabMatchesWrittenPaths } from "@/lib/ide/agent-sync";
import type { RunTestsResult } from "@/lib/cli/ide-tools";

const WORKSPACE_STORAGE_KEY = "toneclaw-ide-workspace";

export interface TabConflict {
  path: string;
  reason: string;
}

interface IdeContextValue {
  workspaceRoot: string | null;
  openTabs: string[];
  activeTab: string | null;
  dirtyTabs: Record<string, string>;
  flashedTab: string | null;
  reloadNonce: Record<string, number>;
  conflict: TabConflict | null;
  lastTestResult: RunTestsResult | null;
  setWorkspace: (root: string | null) => void;
  openFile: (path: string) => void;
  closeTab: (path: string) => void;
  setActiveTab: (path: string) => void;
  setDirty: (path: string, content: string | null) => void;
  saveTab: (path: string, savedContent: string) => Promise<{ ok: boolean; error?: string }>;
  reloadTab: (path: string) => void;
  resolveConflict: () => void;
  /** Feeds an agent tool-call outcome from the chat loop into the editor sync logic (WP-39 item 5). */
  applyAgentToolResult: (action: string, params: Record<string, unknown>, success: boolean, result: unknown) => void;
}

const IdeContext = createContext<IdeContextValue | null>(null);

export function IdeProvider({ children }: { children: React.ReactNode }) {
  // Lazy initializer (not a mount effect): reads the persisted workspace synchronously
  // on first client render. Guarded because this file is also evaluated server-side
  // during `next build`'s static export pass, where `window` does not exist.
  const [workspaceRoot, setWorkspaceRoot] = useState<string | null>(() =>
    typeof window !== "undefined" ? window.localStorage.getItem(WORKSPACE_STORAGE_KEY) : null
  );
  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [activeTab, setActiveTabState] = useState<string | null>(null);
  const [dirtyTabs, setDirtyTabs] = useState<Record<string, string>>({});
  const [flashedTab, setFlashedTab] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<Record<string, number>>({});
  const [conflict, setConflict] = useState<TabConflict | null>(null);
  const [lastTestResult, setAgentTestResult] = useState<RunTestsResult | null>(null);

  const setWorkspace = useCallback((root: string | null) => {
    setWorkspaceRoot(root);
    setOpenTabs([]);
    setActiveTabState(null);
    setDirtyTabs({});
    setConflict(null);
    if (root) {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, root);
    } else {
      window.localStorage.removeItem(WORKSPACE_STORAGE_KEY);
    }
  }, []);

  const openFile = useCallback((path: string) => {
    setOpenTabs((prev) => (prev.includes(path) ? prev : [...prev, path]));
    setActiveTabState(path);
  }, []);

  const closeTab = useCallback((path: string) => {
    setOpenTabs((prev) => {
      const next = prev.filter((p) => p !== path);
      setActiveTabState((current) => {
        if (current !== path) return current;
        const closedIndex = prev.indexOf(path);
        return next[closedIndex] ?? next[closedIndex - 1] ?? null;
      });
      return next;
    });
    setDirtyTabs((prev) => {
      if (!(path in prev)) return prev;
      const next = { ...prev };
      delete next[path];
      return next;
    });
  }, []);

  const setActiveTab = useCallback((path: string) => {
    setActiveTabState(path);
  }, []);

  const setDirty = useCallback((path: string, content: string | null) => {
    setDirtyTabs((prev) => {
      if (content === null) {
        if (!(path in prev)) return prev;
        const next = { ...prev };
        delete next[path];
        return next;
      }
      return { ...prev, [path]: content };
    });
  }, []);

  const saveTab = useCallback(
    async (path: string, savedContent: string): Promise<{ ok: boolean; error?: string }> => {
      try {
        await writeTextFile(path, savedContent);
        setDirtyTabs((prev) => {
          if (!(path in prev)) return prev;
          const next = { ...prev };
          delete next[path];
          return next;
        });
        return { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : String(err) };
      }
    },
    []
  );

  const reloadTab = useCallback((path: string) => {
    setDirtyTabs((prev) => {
      if (!(path in prev)) return prev;
      const next = { ...prev };
      delete next[path];
      return next;
    });
    setConflict((prev) => (prev?.path === path ? null : prev));
    setReloadNonce((prev) => ({ ...prev, [path]: (prev[path] ?? 0) + 1 }));
    setFlashedTab(path);
    // The tab flashes via a short-lived CSS animation class in editor-tabs.tsx; clear the
    // flag after it plays so re-writing the same file later re-triggers the flash.
    setTimeout(() => setFlashedTab((current) => (current === path ? null : current)), 1000);
  }, []);

  const resolveConflict = useCallback(() => {
    setConflict(null);
  }, []);

  const applyAgentToolResult = useCallback(
    (action: string, params: Record<string, unknown>, success: boolean, result: unknown) => {
      if (action === "run_tests" && success) {
        setAgentTestResult(result as RunTestsResult);
        return;
      }
      if (!success) return;

      const writtenPaths = extractWrittenPaths(action, params, workspaceRoot);
      if (writtenPaths.length === 0) return;

      setOpenTabs((tabs) => {
        for (const tab of tabs) {
          if (!tabMatchesWrittenPaths(tab, writtenPaths)) continue;
          const isDirty = tab in dirtyTabs;
          const decision = decideTabAction({ isOpen: true, isDirty });
          if (decision === "reload") {
            reloadTab(tab);
          } else if (decision === "conflict") {
            setConflict({ path: tab, reason: "O agente alterou este arquivo no disco." });
          }
        }
        return tabs;
      });
    },
    [workspaceRoot, dirtyTabs, reloadTab]
  );

  return (
    <IdeContext.Provider
      value={{
        workspaceRoot,
        openTabs,
        activeTab,
        dirtyTabs,
        flashedTab,
        reloadNonce,
        conflict,
        lastTestResult,
        setWorkspace,
        openFile,
        closeTab,
        setActiveTab,
        setDirty,
        saveTab,
        reloadTab,
        resolveConflict,
        applyAgentToolResult,
      }}
    >
      {children}
    </IdeContext.Provider>
  );
}

export function useIdeContext(): IdeContextValue {
  const ctx = useContext(IdeContext);
  if (!ctx) throw new Error("useIdeContext must be used within an IdeProvider");
  return ctx;
}
