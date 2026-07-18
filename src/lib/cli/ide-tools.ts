import { execTool } from "@/lib/cli/executor";

export interface RunTestsRun {
  framework: string;
  command: string;
  exit_code: number;
  duration_ms: number;
  passed: boolean;
  counts: { passed: number; failed: number; skipped: number };
  stdout: string;
  stderr: string;
  error?: string;
}

export interface RunTestsResult {
  success: boolean;
  framework: string;
  runs: RunTestsRun[];
  counts: { passed: number; failed: number; skipped: number };
  summary: string;
  duration_ms: number;
}

export async function runTests(): Promise<RunTestsResult | { error: string }> {
  const result = await execTool<RunTestsResult & { error?: string }>({
    bin: "picoclaw",
    args: ["run-tests"],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "run-tests failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}

export interface RepoSearchMatch {
  file: string;
  line: number;
  text: string;
}

export interface RepoSearchResult {
  matches: RepoSearchMatch[];
  truncated: boolean;
  backend: string;
}

export async function repoSearch(pattern: string): Promise<RepoSearchResult | { error: string }> {
  const result = await execTool<RepoSearchResult & { error?: string }>({
    bin: "picoclaw",
    args: ["repo-search", "--pattern", pattern],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "repo-search failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}

export interface GitStatusResult {
  branch: string;
  changes: { status: string; path: string }[];
  clean: boolean;
}

export async function gitStatus(): Promise<GitStatusResult | { error: string }> {
  const result = await execTool<GitStatusResult & { error?: string }>({
    bin: "picoclaw",
    args: ["git-status"],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "git-status failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}

export interface GitDiffResult {
  diff: string;
  line_count: number;
  truncated: boolean;
  name_only: boolean;
  staged: boolean;
  base: string | null;
}

// cmd_git_diff always diffs the whole PROJECT_ROOT tree (no per-file arg on the CLI);
// git-panel.tsx filters the unified diff client-side to the file the user clicked.
export async function gitDiff(): Promise<GitDiffResult | { error: string }> {
  const result = await execTool<GitDiffResult & { error?: string }>({
    bin: "picoclaw",
    args: ["git-diff"],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "git-diff failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}

export interface GitCommitResult {
  committed: boolean;
  sha: string;
  message: string;
}

export async function gitCommit(message: string): Promise<GitCommitResult | { error: string }> {
  const result = await execTool<GitCommitResult & { error?: string }>({
    bin: "picoclaw",
    args: ["git-commit", "--message", message],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "git-commit failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}
