import { execFileRead, execFileWrite, execShell, execExcelCreate, execWordCreate } from "@/lib/cli/executor";
import { execTool } from "@/lib/cli/executor";
import type { ToolActionSafety } from "@/lib/types";
import toolSchemas from "../../../agent/tool-schemas.json";
import permissionProfilesData from "../../../agent/permission-profiles.json";

export interface ToolCall {
  action: string;
  params: Record<string, unknown>;
}

export interface ToolPolicyDecision {
  classification: ToolActionSafety;
  reason?: string;
}

export interface ToolResult {
  action: string;
  params: Record<string, unknown>;
  result: unknown;
  error?: string;
  classification: ToolActionSafety;
  reason?: string;
}

type ToolExecutor = (params: Record<string, unknown>) => Promise<unknown>;

const TOOL_POLICY = toolSchemas.policy;
const SAFE_ACTIONS = new Set(TOOL_POLICY.safe);
const NEEDS_APPROVAL_ACTIONS = new Set(TOOL_POLICY.needs_approval);
const BLOCKED_PATH_PREFIXES = TOOL_POLICY.blocked_path_prefixes.map((prefix) => prefix.toLowerCase());
const BLOCKED_SHELL_PATTERN = new RegExp(TOOL_POLICY.blocked_shell_pattern, "i");

// ── WP-06: risk categories + permission profiles ──────────────────────────
// Additive layer mirroring scripts/picoclaw_core/safety/policy.py's resolve_tool_decision().
// classifyToolCall() itself stays untouched so existing behavior without a profile is unchanged.

export interface ToolRisk {
  category: string;
  reversible: boolean;
  scope_type: string;
}

export type PermissionRule = "allow" | "ask" | "deny";
export type PermissionProfileName = keyof typeof permissionProfilesData.profiles;

const TOOL_RISK: Record<string, ToolRisk> = (TOOL_POLICY as { risk?: Record<string, ToolRisk> }).risk ?? {};
export const PERMISSION_PROFILES = permissionProfilesData.profiles;
const ALWAYS_HARD_DENY_CATEGORIES = new Set(permissionProfilesData.always_hard_deny);
const ALWAYS_NEEDS_APPROVAL_CATEGORIES = new Set(permissionProfilesData.always_needs_approval);

export function getToolRisk(action: string): ToolRisk | undefined {
  return TOOL_RISK[action];
}

export function resolveToolDecision(
  call: ToolCall,
  profile?: PermissionProfileName | string
): ToolPolicyDecision {
  const base = classifyToolCall(call);
  if (base.classification === "blocked" || !profile) {
    return base;
  }

  const risk = TOOL_RISK[call.action];
  if (!risk) {
    return base;
  }

  if (ALWAYS_HARD_DENY_CATEGORIES.has(risk.category)) {
    return { classification: "blocked", reason: `Category "${risk.category}" is always denied` };
  }
  if (ALWAYS_NEEDS_APPROVAL_CATEGORIES.has(risk.category)) {
    return { classification: "needs_approval", reason: `Category "${risk.category}" always needs approval` };
  }

  const rule = (PERMISSION_PROFILES as Record<string, Record<string, PermissionRule>>)[profile]?.[risk.category];
  if (rule === "deny") {
    return { classification: "blocked", reason: `Profile "${profile}" denies category "${risk.category}"` };
  }
  if (rule === "ask") {
    return { classification: "needs_approval", reason: `Profile "${profile}" requires approval for "${risk.category}"` };
  }
  return base;
}

function normalizePathInput(value: unknown): string {
  return String(value ?? "").trim().replace(/\\/g, "/").toLowerCase();
}

function classifyPath(pathInput: unknown): ToolPolicyDecision {
  const normalized = normalizePathInput(pathInput);
  if (!normalized) {
    return { classification: "blocked", reason: "Missing required path" };
  }
  for (const prefix of BLOCKED_PATH_PREFIXES) {
    if (normalized.startsWith(prefix)) {
      return {
        classification: "blocked",
        reason: `Path blocked by policy: ${pathInput}`,
      };
    }
  }
  return { classification: "safe" };
}

export function classifyToolCall(call: ToolCall): ToolPolicyDecision {
  if (!call.action) {
    return { classification: "blocked", reason: "Missing tool action" };
  }

  if (SAFE_ACTIONS.has(call.action)) {
    if (call.action === "file_read" || call.action === "data_read" || call.action === "data_stats" || call.action === "pdf_extract") {
      return classifyPath(call.params.path);
    }
    if (call.action === "doc_compare") {
      const decisionA = classifyPath(call.params.path_a);
      if (decisionA.classification === "blocked") return decisionA;
      return classifyPath(call.params.path_b);
    }
    if (call.action === "fs_scan" || call.action === "fs_plan") {
      return classifyPath(call.params.root);
    }
    if (call.action === "repo_search") {
      // Unlike file_read/data_read, an omitted `path` is a legitimate call (search the whole
      // project) -- repo_search is always scoped to the project root by the backend, so only
      // check blocked prefixes when a path was actually supplied; don't treat "missing" as blocked.
      const rawPath = call.params.path;
      if (rawPath === undefined || rawPath === null || String(rawPath).trim() === "") {
        return { classification: "safe" };
      }
      return classifyPath(rawPath);
    }
    return { classification: "safe" };
  }

  if (NEEDS_APPROVAL_ACTIONS.has(call.action)) {
    if (call.action === "shell") {
      const command = String(call.params.command ?? "").trim();
      if (!command) {
        return { classification: "blocked", reason: "Shell command is required" };
      }
      if (BLOCKED_SHELL_PATTERN.test(command)) {
        return { classification: "blocked", reason: `Command blocked by policy: ${command}` };
      }
      return { classification: "needs_approval", reason: "Shell command needs explicit approval" };
    }

    if (
      call.action === "file_write" ||
      call.action === "excel_create" ||
      call.action === "word_create" ||
      call.action === "excel_edit" ||
      call.action === "word_edit"
    ) {
      const pathDecision = classifyPath(call.params.path);
      if (pathDecision.classification === "blocked") {
        return pathDecision;
      }
      return { classification: "needs_approval", reason: "File write operation needs explicit approval" };
    }

    if (call.action === "apply_patch") {
      const patch = String(call.params.patch ?? "").trim();
      if (!patch) {
        return { classification: "blocked", reason: "Patch payload is required" };
      }
      return { classification: "needs_approval", reason: "Patch application needs explicit approval" };
    }

    if (call.action === "data_plot") {
      const pathDecision = classifyPath(call.params.out_path);
      if (pathDecision.classification === "blocked") {
        return pathDecision;
      }
      return { classification: "needs_approval", reason: "Writing a plot file needs explicit approval" };
    }

    if (call.action === "fs_apply") {
      return { classification: "needs_approval", reason: "Applying a batch file manifest needs explicit approval" };
    }

    if (call.action === "fs_undo") {
      return { classification: "needs_approval", reason: "Undoing a batch file manifest needs explicit approval" };
    }

    if (call.action === "git_branch") {
      const taskId = String(call.params.task_id ?? "").trim();
      if (!taskId) {
        return { classification: "blocked", reason: "task_id is required" };
      }
      return { classification: "needs_approval", reason: "Creating a branch needs explicit approval" };
    }

    if (call.action === "git_commit") {
      const message = String(call.params.message ?? "").trim();
      if (!message) {
        return { classification: "blocked", reason: "Commit message is required" };
      }
      return { classification: "needs_approval", reason: "Committing changes needs explicit approval" };
    }

    return { classification: "needs_approval", reason: "Action needs explicit approval" };
  }

  return {
    classification: "blocked",
    reason: `Unknown tool action: "${call.action}"`,
  };
}

async function ragSearch(params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({
    bin: "minirag",
    args: [
      "query",
      "--text",
      String(params.query ?? ""),
      "--top-k",
      String(params.top_k ?? 3),
      "--output",
      "json",
    ],
    parseJson: true,
  });
  return result.data ?? { error: "RAG query failed" };
}

async function webSearch(params: Record<string, unknown>): Promise<unknown> {
  const args = [
    "web-search",
    "--query",
    String(params.query ?? ""),
    "--max-results",
    String(params.max_results ?? params.top_k ?? 5),
  ];
  if (params.categories) args.push("--categories", String(params.categories));
  if (params.language) args.push("--language", String(params.language));
  if (params.time_range || params.freshness) args.push("--time-range", String(params.time_range ?? params.freshness));
  if (params.timeout) args.push("--timeout", String(params.timeout));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "web_search failed" };
}

async function webFetch(params: Record<string, unknown>): Promise<unknown> {
  const args = [
    "web-fetch",
    "--url",
    String(params.url ?? ""),
    "--max-chars",
    String(params.max_chars ?? 12000),
  ];
  if (params.timeout) args.push("--timeout", String(params.timeout));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "web_fetch failed" };
}

async function taskCreate(params: Record<string, unknown>): Promise<unknown> {
  const args = ["add", String(params.title ?? "")];
  const projectId = params.project_id ?? params.project;
  if (projectId !== undefined && projectId !== null && String(projectId).trim()) {
    args.push("--project", String(projectId));
  }
  if (params.priority !== undefined && params.priority !== null) {
    args.push("--priority", String(params.priority));
  }
  if (typeof params.description === "string" && params.description.trim()) {
    args.push("--description", params.description);
  }
  const dueDate = params.due_date ?? params.due;
  if (typeof dueDate === "string" && dueDate.trim()) {
    args.push("--due", dueDate);
  }
  const result = await execTool<unknown>({
    bin: "vja",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "task_create failed" };
}

async function taskList(_params: Record<string, unknown>): Promise<unknown> {
  const args = ["ls", "--json"];
  const projectId = _params.project_id ?? _params.project;
  if (projectId !== undefined && projectId !== null && String(projectId).trim()) {
    args.push("--project", String(projectId));
  }
  const result = await execTool<unknown>({
    bin: "vja",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "task_list failed" };
}

async function taskUpdate(params: Record<string, unknown>): Promise<unknown> {
  const taskIds = Array.isArray(params.task_ids) ? params.task_ids : [];
  const args = ["task-update-batch", "--task-ids-json", JSON.stringify(taskIds)];
  if (typeof params.title === "string") args.push("--title", params.title);
  if (params.priority !== undefined && params.priority !== null) args.push("--priority", String(params.priority));
  if (typeof params.due_date === "string") args.push("--due-date", params.due_date);
  if (params.due_date_shift_days !== undefined && params.due_date_shift_days !== null) {
    args.push("--due-date-shift-days", String(params.due_date_shift_days));
  }
  if (params.done !== undefined && params.done !== null) args.push("--done", String(params.done));

  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "task_update failed" };
}

async function projectReport(params: Record<string, unknown>): Promise<unknown> {
  const args = ["project-report"];
  const projectId = params.project_id ?? params.project;
  if (projectId !== undefined && projectId !== null && String(projectId).trim()) {
    args.push("--project", String(projectId));
  }
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "project_report failed" };
}

function pushOptionalDataArgs(args: string[], params: Record<string, unknown>): void {
  if (params.format) args.push("--format", String(params.format));
  if (params.table) args.push("--table", String(params.table));
  if (params.sheet) args.push("--sheet", String(params.sheet));
  if (params.max_rows !== undefined && params.max_rows !== null) {
    args.push("--max-rows", String(params.max_rows));
  }
}

async function dataRead(params: Record<string, unknown>): Promise<unknown> {
  const args = ["data-read", "--path", String(params.path ?? "")];
  if (params.sample_rows !== undefined && params.sample_rows !== null) {
    args.push("--sample-rows", String(params.sample_rows));
  }
  pushOptionalDataArgs(args, params);
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "data_read failed" };
}

async function dataStats(params: Record<string, unknown>): Promise<unknown> {
  const args = ["data-stats", "--path", String(params.path ?? "")];
  pushOptionalDataArgs(args, params);
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "data_stats failed" };
}

async function dataPlot(params: Record<string, unknown>): Promise<unknown> {
  const args = [
    "data-plot",
    "--path", String(params.path ?? ""),
    "--x-key", String(params.x_key ?? ""),
    "--y-key", String(params.y_key ?? ""),
    "--out-path", String(params.out_path ?? ""),
  ];
  if (params.title) args.push("--title", String(params.title));
  pushOptionalDataArgs(args, params);
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "data_plot failed" };
}

function pushExtensionArgs(args: string[], params: Record<string, unknown>): void {
  const extensions = Array.isArray(params.extensions) ? params.extensions : [];
  for (const ext of extensions) args.push("--extension", String(ext));
  if (params.name_pattern) args.push("--name-pattern", String(params.name_pattern));
}

async function fsScan(params: Record<string, unknown>): Promise<unknown> {
  const args = ["fs-scan", "--root", String(params.root ?? "")];
  pushExtensionArgs(args, params);
  if (params.recursive === false) args.push("--no-recursive");
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "fs_scan failed" };
}

async function fsPlan(params: Record<string, unknown>): Promise<unknown> {
  const args = ["fs-plan", "--root", String(params.root ?? ""), "--action", String(params.action ?? "")];
  pushExtensionArgs(args, params);
  if (params.rename_find) args.push("--rename-find", String(params.rename_find));
  if (params.rename_replace) args.push("--rename-replace", String(params.rename_replace));
  if (params.compress_dest) args.push("--compress-dest", String(params.compress_dest));
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "fs_plan failed" };
}

async function fsApply(params: Record<string, unknown>): Promise<unknown> {
  const args = ["fs-apply", "--manifest-id", String(params.manifest_id ?? "")];
  if (params.confirm_large_batch) args.push("--confirm-large-batch");
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "fs_apply failed" };
}

async function fsUndo(params: Record<string, unknown>): Promise<unknown> {
  const args = ["fs-undo", "--manifest-id", String(params.manifest_id ?? "")];
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "fs_undo failed" };
}

async function gitStatus(_params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({ bin: "picoclaw", args: ["git-status"], parseJson: true });
  return result.data ?? { error: result.error ?? "git_status failed" };
}

async function repoSearch(params: Record<string, unknown>): Promise<unknown> {
  const args = ["repo-search", "--pattern", String(params.pattern ?? "")];
  if (params.path) args.push("--path", String(params.path));
  if (params.max_results !== undefined && params.max_results !== null) {
    args.push("--max-results", String(params.max_results));
  }
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "repo_search failed" };
}

async function gitBranch(params: Record<string, unknown>): Promise<unknown> {
  const args = ["git-branch", "--task-id", String(params.task_id ?? "")];
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "git_branch failed" };
}

async function gitCommit(params: Record<string, unknown>): Promise<unknown> {
  const args = ["git-commit", "--message", String(params.message ?? "")];
  if (params.task_id) args.push("--task-id", String(params.task_id));
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "git_commit failed" };
}

async function calendarList(params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({
    bin: "gogcli",
    args: ["calendar", "events", "list", "--days", String(params.days ?? 7), "--output", "json"],
    parseJson: true,
  });
  return result.data ?? { error: "Calendar query failed" };
}

async function emailList(_params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({
    bin: "himalaya",
    args: ["list"],
    parseJson: false,
  });
  return { emails: result.raw };
}

function toBase64(text: string): string {
  return typeof btoa === "function" ? btoa(unescape(encodeURIComponent(text))) : Buffer.from(text, "utf-8").toString("base64");
}

async function emailDraft(params: Record<string, unknown>): Promise<unknown> {
  const args = [
    "email-draft",
    "--to",
    String(params.to ?? ""),
    "--subject",
    String(params.subject ?? ""),
    "--body-b64",
    toBase64(String(params.body ?? "")),
  ];
  if (params.thread_ref) args.push("--thread-ref", String(params.thread_ref));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "email_draft failed" };
}

async function emailSend(params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({
    bin: "picoclaw",
    args: ["email-send", "--draft-id", String(params.draft_id ?? "")],
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "email_send failed" };
}

async function gitDiff(params: Record<string, unknown>): Promise<unknown> {
  const args = ["git-diff"];
  if (params.staged) args.push("--staged");
  if (params.name_only) args.push("--name-only");
  if (params.base) args.push("--base", String(params.base));
  if (params.max_lines) args.push("--max-lines", String(params.max_lines));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "git_diff failed" };
}

async function runTests(params: Record<string, unknown>): Promise<unknown> {
  const args = ["run-tests"];
  if (params.framework) args.push("--framework", String(params.framework));
  if (params.command) args.push("--command", String(params.command));
  if (params.timeout) args.push("--timeout", String(params.timeout));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "run_tests failed" };
}

async function applyPatch(params: Record<string, unknown>): Promise<unknown> {
  const patch = String(params.patch ?? "");
  const patchB64 =
    typeof btoa === "function"
      ? btoa(unescape(encodeURIComponent(patch)))
      : Buffer.from(patch, "utf-8").toString("base64");
  const args = ["apply-patch", "--patch-b64", patchB64];
  if (params.validate) args.push("--validate", String(params.validate));
  if (params.timeout) args.push("--timeout", String(params.timeout));

  const result = await execTool<unknown>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "apply_patch failed" };
}

async function pdfExtract(params: Record<string, unknown>): Promise<unknown> {
  const result = await execTool<unknown>({
    bin: "picoclaw",
    args: ["pdf-extract", "--path", String(params.path ?? "")],
    parseJson: true,
  });
  return result.data ?? { error: result.error ?? "pdf_extract failed" };
}

async function excelEdit(params: Record<string, unknown>): Promise<unknown> {
  const operations = Array.isArray(params.operations) ? params.operations : [];
  const args = [
    "excel-edit",
    "--path", String(params.path ?? ""),
    "--operations-b64", toBase64(JSON.stringify(operations)),
  ];
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "excel_edit failed" };
}

async function wordEdit(params: Record<string, unknown>): Promise<unknown> {
  const operations = Array.isArray(params.operations) ? params.operations : [];
  const args = [
    "word-edit",
    "--path", String(params.path ?? ""),
    "--operations-b64", toBase64(JSON.stringify(operations)),
  ];
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "word_edit failed" };
}

async function docCompare(params: Record<string, unknown>): Promise<unknown> {
  const args = ["doc-compare", "--path-a", String(params.path_a ?? ""), "--path-b", String(params.path_b ?? "")];
  const result = await execTool<unknown>({ bin: "picoclaw", args, parseJson: true });
  return result.data ?? { error: result.error ?? "doc_compare failed" };
}

const TOOL_REGISTRY: Record<string, ToolExecutor> = {
  file_read: (p) => execFileRead(String(p.path ?? "")) as Promise<unknown>,
  file_write: (p) =>
    execFileWrite(String(p.path ?? ""), String(p.content ?? "")) as Promise<unknown>,
  shell: (p) =>
    execShell(
      String(p.command ?? ""),
      p.cwd ? String(p.cwd) : undefined,
      p.timeout ? Number(p.timeout) : 30
    ) as Promise<unknown>,
  excel_create: (p) =>
    execExcelCreate(
      String(p.path ?? ""),
      (p.rows as unknown[][]) ?? [],
      p.sheet ? String(p.sheet) : "Sheet1",
      p.sheets as Array<{ name: string; rows: unknown[][] }> | undefined
    ) as Promise<unknown>,
  word_create: (p) =>
    execWordCreate(
      String(p.path ?? ""),
      String(p.content ?? "")
    ) as Promise<unknown>,
  git_diff: gitDiff,
  run_tests: runTests,
  apply_patch: applyPatch,
  rag_search: ragSearch,
  web_search: webSearch,
  web_fetch: webFetch,
  task_create: taskCreate,
  task_list: taskList,
  calendar_list: calendarList,
  email_list: emailList,
  email_draft: emailDraft,
  email_send: emailSend,
  task_update: taskUpdate,
  project_report: projectReport,
  data_read: dataRead,
  data_stats: dataStats,
  data_plot: dataPlot,
  fs_scan: fsScan,
  fs_plan: fsPlan,
  fs_apply: fsApply,
  fs_undo: fsUndo,
  git_status: gitStatus,
  repo_search: repoSearch,
  git_branch: gitBranch,
  git_commit: gitCommit,
  pdf_extract: pdfExtract,
  excel_edit: excelEdit,
  word_edit: wordEdit,
  doc_compare: docCompare,
};

export async function dispatchTool(
  call: ToolCall,
  options?: { allowNeedsApproval?: boolean; permissionProfile?: PermissionProfileName | string }
): Promise<ToolResult> {
  const policy = resolveToolDecision(call, options?.permissionProfile);
  if (policy.classification === "blocked") {
    return {
      action: call.action,
      params: call.params,
      result: null,
      error: policy.reason ?? "Action blocked by policy",
      classification: policy.classification,
      reason: policy.reason,
    };
  }

  if (policy.classification === "needs_approval" && !options?.allowNeedsApproval) {
    return {
      action: call.action,
      params: call.params,
      result: null,
      error: policy.reason ?? "Action requires approval",
      classification: policy.classification,
      reason: policy.reason,
    };
  }

  const executor = TOOL_REGISTRY[call.action];
  if (!executor) {
    return {
      action: call.action,
      params: call.params,
      result: null,
      error: `Unknown tool action: "${call.action}". Available: ${Object.keys(TOOL_REGISTRY).join(", ")}`,
      classification: "blocked",
      reason: "Tool action not registered",
    };
  }

  try {
    const result = await executor(call.params);
    return {
      action: call.action,
      params: call.params,
      result,
      classification: policy.classification,
      reason: policy.reason,
    };
  } catch (err: any) {
    return {
      action: call.action,
      params: call.params,
      result: null,
      error: err?.message ?? String(err),
      classification: policy.classification,
      reason: policy.reason,
    };
  }
}
