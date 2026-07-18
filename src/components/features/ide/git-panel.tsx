"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { RefreshCw, GitBranch } from "@/components/ui/pixel-icon";
import { gitStatus, gitDiff, gitCommit, type GitStatusResult } from "@/lib/cli/ide-tools";
import { splitDiffByFile } from "@/lib/ide/git-diff";
import { cn } from "@/lib/utils";

function statusColor(status: string): string {
  if (status.includes("D")) return "text-status-error";
  if (status === "??" || status.includes("A")) return "text-status-online";
  return "text-status-warning";
}

export function GitPanel() {
  const [status, setStatus] = useState<GitStatusResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [diffSegments, setDiffSegments] = useState<Record<string, string>>({});
  const [commitOpen, setCommitOpen] = useState(false);
  const [commitMessage, setCommitMessage] = useState("");
  const [committing, setCommitting] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    const outcome = await gitStatus();
    setLoading(false);
    if ("error" in outcome) {
      setError(outcome.error);
      setStatus(null);
      return;
    }
    setStatus(outcome);
  };

  // Refreshes when the git tab is mounted (not when the IDE mounts), matching the WP-39 spec's
  // "no polling" rule -- the user must open the tab or click refresh to see fresh state.
  useEffect(() => {
    let cancelled = false;
    // loading/error already start at their correct initial values (useState(true)/useState(null)) --
    // no synchronous setState needed before the async fetch (react-hooks/set-state-in-effect).
    gitStatus().then((outcome) => {
      if (cancelled) return;
      setLoading(false);
      if ("error" in outcome) {
        setError(outcome.error);
        setStatus(null);
        return;
      }
      setStatus(outcome);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const openFileDiff = async (path: string) => {
    setSelectedFile(path);
    if (diffSegments[path]) return;
    const outcome = await gitDiff();
    if ("error" in outcome) {
      setError(outcome.error);
      return;
    }
    setDiffSegments(splitDiffByFile(outcome.diff));
  };

  const commit = async () => {
    if (!commitMessage.trim()) return;
    setCommitting(true);
    setError(null);
    const outcome = await gitCommit(commitMessage.trim());
    setCommitting(false);
    if ("error" in outcome) {
      setError(outcome.error);
      return;
    }
    setCommitOpen(false);
    setCommitMessage("");
    setSelectedFile(null);
    setDiffSegments({});
    await refresh();
  };

  if (loading) {
    return <div className="flex h-full items-center justify-center text-xs text-muted-foreground">carregando...</div>;
  }

  if (error && !status) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center">
        <p className="text-xs text-destructive">{error}</p>
        <p className="text-xs text-muted-foreground">git init e opcional (decisao P3).</p>
        <Button size="sm" variant="outline" onClick={() => void refresh()}>
          <RefreshCw className="h-3.5 w-3.5" />
          tentar de novo
        </Button>
      </div>
    );
  }

  if (!status) return null;

  return (
    <div className="flex h-full min-h-0 gap-2 p-2">
      <div className="flex w-56 shrink-0 flex-col gap-2 border-r-2 border-border pr-2">
        <div className="flex items-center justify-between gap-1">
          <span className="flex min-w-0 items-center gap-1 truncate text-xs font-bold text-foreground">
            <GitBranch className="h-3.5 w-3.5 shrink-0" />
            {status.branch || "(sem branch)"}
          </span>
          <button type="button" onClick={() => void refresh()} title="Atualizar" className="shrink-0 text-muted-foreground hover:text-foreground">
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto">
          {status.clean ? (
            <p className="text-xs text-muted-foreground">Nada modificado.</p>
          ) : (
            status.changes.map((change) => (
              <button
                key={change.path}
                type="button"
                onClick={() => void openFileDiff(change.path)}
                className={cn(
                  "flex w-full items-center gap-1.5 truncate px-1 py-0.5 text-left font-mono text-xs hover:bg-muted",
                  selectedFile === change.path && "bg-muted"
                )}
              >
                <span className={cn("w-4 shrink-0 font-bold", statusColor(change.status))}>{change.status}</span>
                <span className="truncate text-foreground">{change.path}</span>
              </button>
            ))
          )}
        </div>
        {!status.clean && (
          <Button size="sm" onClick={() => setCommitOpen(true)}>
            commit
          </Button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-auto border-2 border-border bg-background p-2 font-mono text-xs">
        {error && <p className="mb-2 text-destructive">{error}</p>}
        {selectedFile && diffSegments[selectedFile] ? (
          diffSegments[selectedFile].split("\n").map((line, i) => (
            <div
              key={i}
              className={cn(
                "whitespace-pre-wrap",
                line.startsWith("+") && !line.startsWith("+++") && "bg-status-online/15 text-status-online",
                line.startsWith("-") && !line.startsWith("---") && "bg-status-error/15 text-status-error"
              )}
            >
              {line}
            </div>
          ))
        ) : (
          <p className="text-muted-foreground">Selecione um arquivo modificado para ver o diff.</p>
        )}
      </div>

      {commitOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4">
          <div className="w-full max-w-md border-2 border-border bg-card p-4 shadow-pixel">
            <h3 className="mb-2 text-sm font-bold text-foreground">Commit</h3>
            <p className="mb-2 text-xs text-muted-foreground">
              Sera commitado: {status.changes.length} arquivo(s).
            </p>
            <textarea
              autoFocus
              value={commitMessage}
              onChange={(e) => setCommitMessage(e.target.value)}
              placeholder="mensagem do commit"
              rows={3}
              className="mb-3 w-full resize-none border-2 border-border bg-background p-2 text-xs outline-none"
            />
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setCommitOpen(false)} disabled={committing}>
                cancelar
              </Button>
              <Button size="sm" onClick={() => void commit()} disabled={committing || !commitMessage.trim()}>
                {committing ? "commitando..." : "confirmar commit"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
