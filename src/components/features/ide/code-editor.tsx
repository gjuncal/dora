"use client";

import { useEffect, useMemo, useState } from "react";
import CodeMirror, { EditorView } from "@uiw/react-codemirror";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { tags as t } from "@lezer/highlight";
import { unifiedMergeView } from "@codemirror/merge";
import { python } from "@codemirror/lang-python";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { yaml } from "@codemirror/lang-yaml";
import { markdown } from "@codemirror/lang-markdown";
import { open as openFile, stat, readTextFile } from "@tauri-apps/plugin-fs";
import { languageForPath } from "@/lib/ide/language-map";
import { isBinaryContent, BINARY_DETECTION_SCAN_BYTES } from "@/lib/ide/binary-detect";
import { FileText } from "@/components/ui/pixel-icon";

const MAX_EDITOR_BYTES = 1024 * 1024;
const TRUNCATED_PREVIEW_CHARS = 200_000;

const pixelTheme = EditorView.theme({
  "&": {
    backgroundColor: "hsl(var(--card))",
    color: "hsl(var(--foreground))",
    height: "100%",
    fontSize: "13px",
  },
  ".cm-content": {
    fontFamily: "var(--font-mono)",
    caretColor: "hsl(var(--primary))",
  },
  ".cm-cursor, .cm-dropCursor": {
    borderLeftColor: "hsl(var(--primary))",
    borderLeftWidth: "2px",
  },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": {
    backgroundColor: "hsl(var(--accent) / 0.25)",
  },
  ".cm-activeLine": { backgroundColor: "hsl(var(--muted))" },
  ".cm-activeLineGutter": { backgroundColor: "hsl(var(--muted))" },
  ".cm-gutters": {
    backgroundColor: "hsl(var(--card))",
    color: "hsl(var(--muted-foreground))",
    border: "none",
    borderRight: "2px solid hsl(var(--border))",
  },
  ".cm-scroller": { fontFamily: "var(--font-mono)" },
  ".cm-changedLine": { backgroundColor: "hsl(var(--status-online) / 0.12)" },
  ".cm-deletedChunk": { backgroundColor: "hsl(var(--status-error) / 0.12)" },
});

const pixelHighlightStyle = HighlightStyle.define([
  { tag: t.keyword, color: "hsl(var(--primary))", fontWeight: "bold" },
  { tag: [t.string, t.special(t.string)], color: "hsl(var(--accent))" },
  { tag: t.comment, color: "hsl(var(--muted-foreground))", fontStyle: "italic" },
  { tag: [t.number, t.bool, t.null], color: "hsl(var(--role-scientist))" },
  { tag: t.function(t.variableName), color: "hsl(var(--role-developer))" },
  { tag: t.definition(t.variableName), color: "hsl(var(--foreground))" },
  { tag: t.propertyName, color: "hsl(var(--foreground))" },
  { tag: t.operator, color: "hsl(var(--foreground))" },
]);

function languageExtensions(path: string) {
  switch (languageForPath(path)) {
    case "python":
      return [python()];
    case "javascript":
      return [javascript({ jsx: true, typescript: true })];
    case "json":
      return [json()];
    case "yaml":
      return [yaml()];
    case "markdown":
      return [markdown()];
    default:
      return [];
  }
}

type LoadState =
  | { status: "loading" }
  | { status: "binary" }
  | { status: "error"; message: string }
  | { status: "ready"; content: string; truncated: boolean };

interface CodeEditorProps {
  path: string;
  /** Dirty in-memory content for this tab, if any (lifted to ide-context so Ctrl+S/tabs can see it). */
  dirtyContent?: string;
  onChange?: (content: string) => void;
  /** When true, renders a read-only unified diff of the saved content vs. `dirtyContent` instead of the editor. */
  showDiff?: boolean;
  /** 1-indexed line to scroll into view on open (used by the search panel's "open at line"). */
  scrollToLine?: number;
}

export function CodeEditor({ path, dirtyContent, onChange, showDiff, scrollToLine }: CodeEditorProps) {
  // The parent keys this component by `path` (see ide-layout.tsx), so a path change
  // always remounts it fresh -- no in-effect reset to "loading" is needed here.
  const [state, setState] = useState<LoadState>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const info = await stat(path);
        const handle = await openFile(path, { read: true });
        const probe = new Uint8Array(BINARY_DETECTION_SCAN_BYTES);
        await handle.read(probe);
        await handle.close();
        if (isBinaryContent(probe)) {
          if (!cancelled) setState({ status: "binary" });
          return;
        }
        const text = await readTextFile(path);
        if (cancelled) return;
        const truncated = info.size > MAX_EDITOR_BYTES;
        setState({
          status: "ready",
          content: truncated ? text.slice(0, TRUNCATED_PREVIEW_CHARS) : text,
          truncated,
        });
      } catch (err) {
        if (!cancelled) {
          setState({ status: "error", message: err instanceof Error ? err.message : String(err) });
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [path]);

  const baseExtensions = useMemo(
    () => [pixelTheme, syntaxHighlighting(pixelHighlightStyle), ...languageExtensions(path)],
    [path]
  );

  const diffExtensions = useMemo(() => {
    if (state.status !== "ready") return baseExtensions;
    return [...baseExtensions, unifiedMergeView({ original: state.content, mergeControls: false })];
  }, [baseExtensions, state]);

  if (state.status === "loading") {
    return (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">carregando...</div>
    );
  }

  if (state.status === "error") {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-sm text-destructive">
        <p>Erro ao abrir o arquivo</p>
        <p className="max-w-md text-xs text-muted-foreground">{state.message}</p>
      </div>
    );
  }

  if (state.status === "binary") {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground">
        <FileText className="h-8 w-8" />
        <p>Arquivo binario — pre-visualizacao nao disponivel</p>
      </div>
    );
  }

  if (showDiff) {
    return (
      <div className="flex h-full flex-col">
        <div className="min-h-0 flex-1 overflow-auto">
          <CodeMirror
            value={dirtyContent ?? state.content}
            height="100%"
            theme="none"
            editable={false}
            basicSetup={{ highlightActiveLine: false }}
            extensions={diffExtensions}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {state.truncated && (
        <div className="border-b-2 border-role-pm/50 bg-role-pm/10 px-3 py-1 text-xs text-foreground">
          Arquivo maior que 1MB — exibindo apenas o inicio (truncado).
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto">
        <CodeMirror
          value={dirtyContent ?? state.content}
          height="100%"
          theme="none"
          basicSetup={{ highlightActiveLine: false }}
          extensions={baseExtensions}
          onChange={(value) => onChange?.(value)}
          onCreateEditor={(view) => {
            if (!scrollToLine) return;
            const line = Math.min(Math.max(1, scrollToLine), view.state.doc.lines);
            const pos = view.state.doc.line(line).from;
            view.dispatch({
              selection: { anchor: pos },
              effects: EditorView.scrollIntoView(pos, { y: "center" }),
            });
          }}
        />
      </div>
    </div>
  );
}
