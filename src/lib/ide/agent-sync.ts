import { extractPatchTargets } from "./patch-targets";

export type AgentTabAction = "reload" | "conflict" | "none";

/** Normalizes path separators and case for comparison across Windows/POSIX-style paths. */
function normalizePath(path: string): string {
  return path.replace(/\\/g, "/").toLowerCase().replace(/\/+$/, "");
}

function resolveAgentPath(agentPath: string, workspaceRoot: string | null): string {
  const normalized = agentPath.replace(/\\/g, "/");
  const isAbsolute = /^[a-zA-Z]:\//.test(normalized) || normalized.startsWith("/");
  if (isAbsolute || !workspaceRoot) return normalized;
  return `${workspaceRoot.replace(/\\/g, "/").replace(/\/+$/, "")}/${normalized}`;
}

/** Paths an agent tool call wrote to, resolved against the IDE workspace root. */
export function extractWrittenPaths(
  action: string,
  params: Record<string, unknown>,
  workspaceRoot: string | null
): string[] {
  if (
    action === "file_write" ||
    action === "excel_create" ||
    action === "word_create" ||
    action === "excel_edit" ||
    action === "word_edit"
  ) {
    const path = typeof params.path === "string" ? params.path : "";
    return path ? [resolveAgentPath(path, workspaceRoot)] : [];
  }
  if (action === "apply_patch") {
    const patch = typeof params.patch === "string" ? params.patch : "";
    return extractPatchTargets(patch).map((p) => resolveAgentPath(p, workspaceRoot));
  }
  return [];
}

/** Does `openTabPath` refer to the same file as one of `writtenPaths`? */
export function tabMatchesWrittenPaths(openTabPath: string, writtenPaths: string[]): boolean {
  const normalizedTab = normalizePath(openTabPath);
  return writtenPaths.some((p) => normalizePath(p) === normalizedTab || normalizedTab.endsWith(normalizePath(p)));
}

/**
 * Decides what should happen to an open editor tab after the agent wrote to its file:
 * clean tabs reload silently, dirty tabs surface a conflict banner instead of losing edits.
 */
export function decideTabAction(opts: { isOpen: boolean; isDirty: boolean }): AgentTabAction {
  if (!opts.isOpen) return "none";
  return opts.isDirty ? "conflict" : "reload";
}
