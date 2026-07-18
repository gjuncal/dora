"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { readTextFile } from "@tauri-apps/plugin-fs";
import { useIdeContext } from "@/lib/context/ide-context";
import { useChatContext } from "@/lib/context/chat-context";
import { ChatPanel } from "@/components/features/chat/chat-panel";
import { InputBar } from "@/components/features/chat/input-bar";
import { Button } from "@/components/ui/button";
import { WorkspacePicker } from "./workspace-picker";
import { FileTree } from "./file-tree";
import { EditorTabs } from "./editor-tabs";
import { CodeEditor } from "./code-editor";
import { BottomPanel, type BottomTab } from "./bottom-panel";
import { toggleLowResourceMode } from "@/lib/cli/low-resource";
import type { Attachment } from "@/lib/types";

function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

export function IdeLayout() {
  const ide = useIdeContext();
  const chat = useChatContext();
  const router = useRouter();

  const [bottomCollapsed, setBottomCollapsed] = useState(false);
  const [bottomTab, setBottomTab] = useState<BottomTab>("tests");
  const [showDiff, setShowDiff] = useState(false);
  const [pendingClose, setPendingClose] = useState<string | null>(null);
  const [scrollRequest, setScrollRequest] = useState<{ path: string; line: number; nonce: number } | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  // WP-39 item 5: register the agent-editor sync observer only while /ide is mounted.
  useEffect(() => {
    if (!chat) return;
    chat.setToolResultObserver(ide.applyAgentToolResult);
    return () => chat.setToolResultObserver(null);
  }, [chat, ide.applyAgentToolResult]);

  const saveActive = async () => {
    const path = ide.activeTab;
    if (!path || !(path in ide.dirtyTabs)) return;
    const result = await ide.saveTab(path, ide.dirtyTabs[path]);
    setSaveError(result.ok ? null : (result.error ?? "Falha ao salvar."));
  };

  const requestCloseTab = (path: string) => {
    if (path in ide.dirtyTabs) {
      setPendingClose(path);
    } else {
      ide.closeTab(path);
    }
  };

  const openAtLine = (path: string, line: number) => {
    ide.openFile(path);
    setScrollRequest((prev) => ({ path, line, nonce: (prev?.nonce ?? 0) + 1 }));
    setShowDiff(false);
  };

  // WP-39 item 6: shortcuts scoped to /ide only, cleaned up on unmount -- never global.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (!e.ctrlKey) return;
      if (e.key === "s" || e.key === "S") {
        e.preventDefault();
        void saveActive();
      } else if ((e.key === "f" || e.key === "F") && e.shiftKey) {
        e.preventDefault();
        setBottomCollapsed(false);
        setBottomTab("search");
        setTimeout(() => searchInputRef.current?.focus(), 0);
      } else if (e.key === "w" || e.key === "W") {
        e.preventDefault();
        if (ide.activeTab) requestCloseTab(ide.activeTab);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ide.activeTab, ide.dirtyTabs]);

  const requestActiveFileAttachment = async (): Promise<Attachment | null> => {
    if (!ide.activeTab) return null;
    try {
      const content = await readTextFile(ide.activeTab);
      return {
        name: basename(ide.activeTab),
        type: "file",
        url: `data:text/plain;charset=utf-8,${encodeURIComponent(content)}`,
      };
    } catch {
      return null;
    }
  };

  if (!ide.workspaceRoot) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div className="w-full max-w-md">
          <WorkspacePicker onPick={ide.setWorkspace} />
        </div>
      </div>
    );
  }

  if (!chat) return null;

  const activeTab = ide.activeTab;
  const isActiveDirty = !!activeTab && activeTab in ide.dirtyTabs;
  const activeReloadNonce = activeTab ? (ide.reloadNonce[activeTab] ?? 0) : 0;
  const editorKey = activeTab
    ? `${activeTab}:${activeReloadNonce}:${scrollRequest?.path === activeTab ? scrollRequest.nonce : 0}`
    : "";

  return (
    <div
      className="grid h-full min-h-0 overflow-hidden"
      style={{
        gridTemplateColumns: "260px 1fr 380px",
        gridTemplateRows: "1fr auto",
        gridTemplateAreas: "'tree editor chat' 'tree bottom chat'",
      }}
    >
      <div style={{ gridArea: "tree" }} className="flex min-h-0 flex-col border-2 border-border bg-card">
        <div className="flex shrink-0 items-center justify-between border-b-2 border-border px-2 py-1.5">
          <span className="truncate text-xs font-bold text-foreground" title={ide.workspaceRoot}>
            {basename(ide.workspaceRoot)}
          </span>
          <button
            type="button"
            onClick={() => ide.setWorkspace(null)}
            className="shrink-0 text-xs text-muted-foreground hover:text-foreground"
            title="Trocar pasta do projeto"
          >
            trocar
          </button>
        </div>
        <div className="min-h-0 flex-1">
          <FileTree workspaceRoot={ide.workspaceRoot} activePath={ide.activeTab} onOpenFile={ide.openFile} />
        </div>
      </div>

      <div style={{ gridArea: "editor" }} className="flex min-h-0 flex-col border-2 border-l-0 border-border bg-card">
        <EditorTabs
          tabs={ide.openTabs}
          activeTab={ide.activeTab}
          dirtyPaths={new Set(Object.keys(ide.dirtyTabs))}
          flashedTab={ide.flashedTab}
          onSelect={ide.setActiveTab}
          onClose={requestCloseTab}
        />
        {ide.conflict && ide.conflict.path === activeTab && (
          <div className="flex shrink-0 items-center justify-between gap-2 border-b-2 border-status-warning bg-status-warning/10 px-3 py-1.5 text-xs text-foreground">
            <span>{ide.conflict.reason} Recarregar descarta suas edicoes.</span>
            <div className="flex shrink-0 gap-2">
              <Button size="xs" variant="outline" onClick={() => activeTab && ide.reloadTab(activeTab)}>
                recarregar
              </Button>
              <Button size="xs" variant="ghost" onClick={() => ide.resolveConflict()}>
                manter
              </Button>
            </div>
          </div>
        )}
        {isActiveDirty && !ide.conflict && (
          <div className="flex shrink-0 items-center justify-between gap-2 border-b-2 border-border bg-muted px-3 py-1 text-xs">
            <span className="text-muted-foreground">alteracoes nao salvas</span>
            <div className="flex shrink-0 gap-2">
              <Button size="xs" variant="outline" onClick={() => setShowDiff((v) => !v)}>
                {showDiff ? "editar" : "diff"}
              </Button>
              <Button size="xs" onClick={() => void saveActive()}>
                salvar (Ctrl+S)
              </Button>
            </div>
          </div>
        )}
        {saveError && <p className="shrink-0 px-3 py-1 text-xs text-destructive">{saveError}</p>}
        <div className="min-h-0 flex-1">
          {ide.activeTab ? (
            <CodeEditor
              key={editorKey}
              path={ide.activeTab}
              dirtyContent={ide.dirtyTabs[ide.activeTab]}
              onChange={(value) => ide.setDirty(ide.activeTab!, value)}
              showDiff={showDiff && isActiveDirty}
              scrollToLine={scrollRequest?.path === ide.activeTab ? scrollRequest.line : undefined}
            />
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              Selecione um arquivo na arvore
            </div>
          )}
        </div>
      </div>

      <div style={{ gridArea: "bottom" }}>
        <BottomPanel
          ref={searchInputRef}
          testResult={ide.lastTestResult}
          onTestResult={(result) => ide.applyAgentToolResult("run_tests", {}, true, result)}
          lastOutput={ide.lastTestResult?.summary ?? ""}
          onOpenAtLine={openAtLine}
          collapsed={bottomCollapsed}
          onToggleCollapsed={() => setBottomCollapsed((v) => !v)}
          activeTab={bottomTab}
          onActiveTabChange={setBottomTab}
        />
      </div>

      <div style={{ gridArea: "chat" }} className="flex min-h-0 flex-col border-2 border-l-0 border-border bg-card">
        <div className="min-h-0 flex-1">
          <ChatPanel
            className="h-full min-w-0"
            messages={chat.messages}
            isLoading={chat.isLoading}
            loopStatus={chat.loopStatus}
            onApproveTool={chat.approveToolCall}
            onDenyTool={chat.denyToolCall}
            onApproveEscalation={chat.approveEscalation}
            onDenyEscalation={chat.denyEscalation}
          />
        </div>
        <InputBar
          onSend={(msg, role, attachments) =>
            chat.sendMessage(msg, role, attachments ? { attachments } : undefined)
          }
          activeRole={chat.activeRole}
          hideRoleSelector
          onRequestActiveFileAttachment={requestActiveFileAttachment}
          isLoading={chat.isLoading}
          isMax={chat.isMax}
          onMaxChange={chat.setMax}
          onNewChat={chat.newChat}
          onToggleLowResource={() => {
            void toggleLowResourceMode();
          }}
          onNavigate={(path) => router.push(path)}
          isWebSearchEnabled={chat.isWebSearchEnabled}
          onWebSearchChange={chat.setWebSearchEnabled}
          externalProvider={chat.externalProvider}
          onExternalProviderChange={chat.setExternalProvider}
          isOpenClawOnboarding={chat.isOpenClawOnboarding}
          onOpenClawCodexOnboard={chat.runOpenClawCodexOnboard}
          assistantMode={chat.assistantMode}
          onAssistantModeChange={chat.setAssistantMode}
          onStopAgent={chat.stopAgent}
          onSetReadOnly={chat.setReadOnly}
          onDisableShellForRun={chat.disableShellForRun}
          steering={chat.steering}
        />
      </div>

      {pendingClose && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4">
          <div className="w-full max-w-sm border-2 border-border bg-card p-4 shadow-pixel">
            <h3 className="mb-2 text-sm font-bold text-foreground">Fechar aba com alteracoes?</h3>
            <p className="mb-3 truncate text-xs text-muted-foreground" title={pendingClose}>
              {basename(pendingClose)}
            </p>
            <div className="flex justify-end gap-2">
              <Button size="xs" variant="ghost" onClick={() => setPendingClose(null)}>
                cancelar
              </Button>
              <Button
                size="xs"
                variant="destructive"
                onClick={() => {
                  ide.setDirty(pendingClose, null);
                  ide.closeTab(pendingClose);
                  setPendingClose(null);
                }}
              >
                descartar
              </Button>
              <Button
                size="xs"
                onClick={async () => {
                  const content = ide.dirtyTabs[pendingClose];
                  const result = await ide.saveTab(pendingClose, content);
                  if (result.ok) {
                    ide.closeTab(pendingClose);
                    setPendingClose(null);
                  } else {
                    setSaveError(result.error ?? "Falha ao salvar.");
                  }
                }}
              >
                salvar e fechar
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
