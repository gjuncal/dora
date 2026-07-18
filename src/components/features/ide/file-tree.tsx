"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { readDir } from "@tauri-apps/plugin-fs";
import { ChevronRight, ChevronDown, Folder, FolderOpen, FileText } from "@/components/ui/pixel-icon";
import { filterIgnored, sortTreeEntries, type IdeTreeEntry } from "@/lib/ide/file-tree";
import { cn } from "@/lib/utils";

function joinPath(base: string, name: string): string {
  const sep = base.includes("\\") ? "\\" : "/";
  return base.endsWith(sep) ? `${base}${name}` : `${base}${sep}${name}`;
}

interface FileTreeProps {
  workspaceRoot: string;
  activePath: string | null;
  onOpenFile: (path: string) => void;
}

export function FileTree({ workspaceRoot, activePath, onOpenFile }: FileTreeProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  // Arrow up/down move focus between visible tree items (WP-38 keyboard nav).
  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const root = containerRef.current;
    if (!root) return;
    const items = Array.from(root.querySelectorAll<HTMLElement>('[role="treeitem"]'));
    const currentIndex = items.indexOf(document.activeElement as HTMLElement);
    if (currentIndex === -1) return;
    e.preventDefault();
    const nextIndex = e.key === "ArrowDown" ? currentIndex + 1 : currentIndex - 1;
    items[Math.max(0, Math.min(items.length - 1, nextIndex))]?.focus();
  }, []);

  return (
    <div
      ref={containerRef}
      role="tree"
      aria-label="Arvore de arquivos"
      onKeyDown={handleKeyDown}
      className="h-full overflow-y-auto p-1"
    >
      <DirContents key={workspaceRoot} dirPath={workspaceRoot} depth={0} activePath={activePath} onOpenFile={onOpenFile} />
    </div>
  );
}

interface DirContentsProps {
  dirPath: string;
  depth: number;
  activePath: string | null;
  onOpenFile: (path: string) => void;
}

function DirContents({ dirPath, depth, activePath, onOpenFile }: DirContentsProps) {
  // Callers key every DirContents by dirPath (see below and FileTree), so a directory
  // change always remounts fresh -- no in-effect reset of entries/failed is needed here.
  const [entries, setEntries] = useState<IdeTreeEntry[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    readDir(dirPath)
      .then((result) => {
        if (cancelled) return;
        setEntries(sortTreeEntries(filterIgnored(result)));
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [dirPath]);

  if (failed) {
    return <div className="px-2 py-1 text-xs text-destructive">falha ao ler diretorio</div>;
  }
  if (!entries) {
    return <div className="px-2 py-1 text-xs text-muted-foreground">carregando...</div>;
  }
  if (entries.length === 0) {
    return <div className="px-2 py-1 text-xs text-muted-foreground">(vazio)</div>;
  }

  return (
    <ul>
      {entries.map((entry) => (
        <TreeEntry
          key={entry.name}
          entry={entry}
          path={joinPath(dirPath, entry.name)}
          depth={depth}
          activePath={activePath}
          onOpenFile={onOpenFile}
        />
      ))}
    </ul>
  );
}

interface TreeEntryProps {
  entry: IdeTreeEntry;
  path: string;
  depth: number;
  activePath: string | null;
  onOpenFile: (path: string) => void;
}

function TreeEntry({ entry, path, depth, activePath, onOpenFile }: TreeEntryProps) {
  const [expanded, setExpanded] = useState(false);
  const isActive = activePath === path;
  const guides = depth > 0 ? "|  ".repeat(depth - 1) + "+-- " : "";

  const activate = useCallback(() => {
    if (entry.isDirectory) {
      setExpanded((prev) => !prev);
    } else {
      onOpenFile(path);
    }
  }, [entry.isDirectory, onOpenFile, path]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") {
      e.preventDefault();
      activate();
    } else if (e.key === "ArrowRight" && entry.isDirectory && !expanded) {
      e.preventDefault();
      setExpanded(true);
    } else if (e.key === "ArrowLeft" && entry.isDirectory && expanded) {
      e.preventDefault();
      setExpanded(false);
    }
  };

  return (
    <li>
      <div
        role="treeitem"
        aria-expanded={entry.isDirectory ? expanded : undefined}
        aria-selected={isActive}
        tabIndex={0}
        onClick={activate}
        onKeyDown={handleKeyDown}
        className={cn(
          "flex cursor-pointer items-center gap-1 whitespace-pre px-1 py-0.5 font-mono text-xs outline-none hover:bg-muted focus-visible:bg-muted",
          isActive && "bg-primary/15 text-primary"
        )}
      >
        <span className="text-muted-foreground">{guides}</span>
        {entry.isDirectory ? (
          expanded ? (
            <ChevronDown className="h-3 w-3 shrink-0" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0" />
          )
        ) : (
          <span className="inline-block h-3 w-3 shrink-0" />
        )}
        {entry.isDirectory ? (
          expanded ? (
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-primary" />
          ) : (
            <Folder className="h-3.5 w-3.5 shrink-0 text-primary" />
          )
        ) : (
          <FileText className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        )}
        <span className="truncate">{entry.name}</span>
      </div>
      {entry.isDirectory && expanded && (
        <DirContents key={path} dirPath={path} depth={depth + 1} activePath={activePath} onOpenFile={onOpenFile} />
      )}
    </li>
  );
}
