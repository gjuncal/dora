import fs from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  execFileRead: vi.fn(),
  execFileWrite: vi.fn(),
  execShell: vi.fn(),
  execExcelCreate: vi.fn(),
  execWordCreate: vi.fn(),
  execTool: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execFileRead: mocks.execFileRead,
  execFileWrite: mocks.execFileWrite,
  execShell: mocks.execShell,
  execExcelCreate: mocks.execExcelCreate,
  execWordCreate: mocks.execWordCreate,
  execTool: mocks.execTool,
}));

import { classifyToolCall, dispatchTool, getToolRisk, PERMISSION_PROFILES, resolveToolDecision } from "@/lib/agent/tool-registry";

function loadSchemaPolicy() {
  const raw = fs.readFileSync(path.join(process.cwd(), "agent", "tool-schemas.json"), "utf8");
  return JSON.parse(raw).policy as {
    safe: string[];
    needs_approval: string[];
    blocked_path_prefixes: string[];
    blocked_shell_pattern: string;
    risk: Record<string, { category: string; reversible: boolean; scope_type: string }>;
  };
}

function loadPermissionProfiles() {
  const raw = fs.readFileSync(path.join(process.cwd(), "agent", "permission-profiles.json"), "utf8");
  return JSON.parse(raw) as {
    risk_categories: string[];
    always_hard_deny: string[];
    always_needs_approval: string[];
    profiles: Record<string, Record<string, "allow" | "ask" | "deny">>;
  };
}

describe("tool policy classification", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies safe, approval and blocked actions", () => {
    expect(classifyToolCall({ action: "task_list", params: {} }).classification).toBe("safe");
    expect(classifyToolCall({ action: "git_diff", params: {} }).classification).toBe("safe");
    expect(classifyToolCall({ action: "run_tests", params: {} }).classification).toBe("safe");

    const writeDecision = classifyToolCall({
      action: "file_write",
      params: { path: "C:/toneclaw/notes.txt", content: "ok" },
    });
    expect(writeDecision.classification).toBe("needs_approval");

    const blockedShell = classifyToolCall({
      action: "shell",
      params: { command: "rm -rf /" },
    });
    expect(blockedShell.classification).toBe("blocked");

    const blockedPath = classifyToolCall({
      action: "file_read",
      params: { path: "C:/Windows/System32/drivers/etc/hosts" },
    });
    expect(blockedPath.classification).toBe("blocked");

    const patchDecision = classifyToolCall({
      action: "apply_patch",
      params: { patch: "diff --git a/a.txt b/a.txt" },
    });
    expect(patchDecision.classification).toBe("needs_approval");
  });

  it("keeps frontend policy aligned with agent/tool-schemas.json", () => {
    const policy = loadSchemaPolicy();

    for (const action of policy.safe) {
      const params =
        action === "file_read" || action === "data_read" || action === "data_stats" || action === "pdf_extract"
          ? { path: "C:/toneclaw/readme.md" }
          : action === "fs_scan" || action === "fs_plan"
            ? { root: "C:/toneclaw/downloads" }
            : action === "doc_compare"
              ? { path_a: "C:/toneclaw/a.txt", path_b: "C:/toneclaw/b.txt" }
              : {};
      expect(classifyToolCall({ action, params }).classification).toBe("safe");
    }

    for (const action of policy.needs_approval) {
      const params =
        action === "shell"
          ? { command: "echo ok" }
          : action === "apply_patch"
            ? { patch: "diff --git a/a.txt b/a.txt" }
            : action === "data_plot"
              ? { path: "d.csv", out_path: "C:/toneclaw/output.svg" }
              : action === "git_branch"
                ? { task_id: "abc" }
                : action === "git_commit"
                  ? { message: "fix" }
                  : action.includes("write") || action.includes("create") || action.includes("edit")
                    ? { path: "C:/toneclaw/output.txt" }
                    : {};
      expect(classifyToolCall({ action, params }).classification).toBe("needs_approval");
    }

    for (const prefix of policy.blocked_path_prefixes) {
      expect(classifyToolCall({ action: "file_read", params: { path: `${prefix}/secret.txt` } }).classification).toBe(
        "blocked"
      );
    }

    const blockedShell = new RegExp(policy.blocked_shell_pattern, "i");
    expect(blockedShell.test("rm -rf /")).toBe(true);
    expect(classifyToolCall({ action: "shell", params: { command: "rm -rf /" } }).classification).toBe("blocked");
  });

  it("requires explicit approval before executing sensitive actions", async () => {
    mocks.execFileWrite.mockResolvedValue({ written: true, path: "C:/toneclaw/x.txt" });

    const denied = await dispatchTool({
      action: "file_write",
      params: { path: "C:/toneclaw/x.txt", content: "hello" },
    });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execFileWrite).not.toHaveBeenCalled();

    const approved = await dispatchTool(
      {
        action: "file_write",
        params: { path: "C:/toneclaw/x.txt", content: "hello" },
      },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execFileWrite).toHaveBeenCalledTimes(1);
  });

  it("blocks unknown tools", async () => {
    const result = await dispatchTool({ action: "unknown_action", params: {} });
    expect(result.classification).toBe("blocked");
    expect(result.error).toContain("Unknown");
  });

  it("dispatches safe git_diff/run_tests and gated apply_patch", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { diff: "diff --git a/x b/x" },
      raw: "",
      error: null,
    });
    const diffResult = await dispatchTool({ action: "git_diff", params: {} });
    expect(diffResult.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { success: true, summary: "PASS" },
      raw: "",
      error: null,
    });
    const testResult = await dispatchTool({ action: "run_tests", params: { framework: "auto" } });
    expect(testResult.error).toBeUndefined();

    const blockedPatch = await dispatchTool({
      action: "apply_patch",
      params: { patch: "diff --git a/a.txt b/a.txt" },
    });
    expect((blockedPatch.error ?? "").toLowerCase()).toContain("approval");

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { applied: true, rolled_back: false, files: ["a.txt"] },
      raw: "",
      error: null,
    });
    const approvedPatch = await dispatchTool(
      { action: "apply_patch", params: { patch: "diff --git a/a.txt b/a.txt" } },
      { allowNeedsApproval: true }
    );
    expect(approvedPatch.error).toBeUndefined();
  });

  it("dispatches web_search and web_fetch through picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { provider: "searxng", results: [{ title: "Result", url: "https://example.com" }] },
      raw: "",
      error: null,
    });

    const searchResult = await dispatchTool({
      action: "web_search",
      params: { query: "toneclaw", max_results: 2 },
    });

    expect(searchResult.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["web-search", "--query", "toneclaw", "--max-results", "2"],
      parseJson: true,
    });

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { url: "https://example.com", text: "Example text" },
      raw: "",
      error: null,
    });

    const fetchResult = await dispatchTool({
      action: "web_fetch",
      params: { url: "https://example.com", max_chars: 4000 },
    });

    expect(fetchResult.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["web-fetch", "--url", "https://example.com", "--max-chars", "4000"],
      parseJson: true,
    });
  });
});

describe("WP-06 permission profiles", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies every policy tool with a valid risk category", () => {
    const policy = loadSchemaPolicy();
    const profilesData = loadPermissionProfiles();
    const validCategories = new Set(profilesData.risk_categories);
    const policyTools = new Set([...policy.safe, ...policy.needs_approval]);

    for (const name of policyTools) {
      const risk = getToolRisk(name);
      expect(risk, `${name} should have a risk entry`).toBeDefined();
      expect(validCategories.has(risk!.category)).toBe(true);
      expect(["path", "domain", "none"]).toContain(risk!.scope_type);
    }
  });

  it("every profile defines a rule for every risk category", () => {
    const profilesData = loadPermissionProfiles();
    for (const [name, rules] of Object.entries(profilesData.profiles)) {
      expect(Object.keys(rules).sort()).toEqual([...profilesData.risk_categories].sort());
      for (const rule of Object.values(rules)) {
        expect(["allow", "ask", "deny"]).toContain(rule);
      }
    }
  });

  it("matches classifyToolCall when no profile is given (backward compatible)", () => {
    for (const call of [
      { action: "file_read", params: { path: "C:/toneclaw/readme.md" } },
      { action: "file_write", params: { path: "C:/toneclaw/out.txt" } },
      { action: "shell", params: { command: "echo ok" } },
      { action: "unknown_action", params: {} },
    ]) {
      expect(resolveToolDecision(call).classification).toBe(classifyToolCall(call).classification);
      expect(resolveToolDecision(call, undefined).classification).toBe(classifyToolCall(call).classification);
    }
  });

  it("read_only profile blocks writes/shell/network but allows reads", () => {
    expect(
      resolveToolDecision({ action: "file_write", params: { path: "C:/toneclaw/out.txt" } }, "read_only").classification
    ).toBe("blocked");
    expect(resolveToolDecision({ action: "shell", params: { command: "echo ok" } }, "read_only").classification).toBe(
      "blocked"
    );
    expect(
      resolveToolDecision({ action: "web_search", params: { query: "x" } }, "read_only").classification
    ).toBe("blocked");
    expect(
      resolveToolDecision({ action: "file_read", params: { path: "C:/toneclaw/readme.md" } }, "read_only").classification
    ).toBe("safe");
  });

  it("research profile allows network but denies writes and shell", () => {
    expect(resolveToolDecision({ action: "web_search", params: { query: "PFOA" } }, "research").classification).toBe(
      "safe"
    );
    expect(
      resolveToolDecision({ action: "file_write", params: { path: "C:/toneclaw/out.txt" } }, "research").classification
    ).toBe("blocked");
  });

  it("dev and admin profiles keep writes/shell at needs_approval", () => {
    for (const profile of ["dev", "admin"] as const) {
      expect(
        resolveToolDecision({ action: "file_write", params: { path: "C:/toneclaw/out.txt" } }, profile).classification
      ).toBe("needs_approval");
      expect(resolveToolDecision({ action: "shell", params: { command: "echo ok" } }, profile).classification).toBe(
        "needs_approval"
      );
      expect(resolveToolDecision({ action: "web_search", params: { query: "x" } }, profile).classification).toBe(
        "safe"
      );
    }
  });

  it("dispatchTool honors permissionProfile and blocks under read_only", async () => {
    const denied = await dispatchTool(
      { action: "file_write", params: { path: "C:/toneclaw/x.txt", content: "hello" } },
      { permissionProfile: "read_only" }
    );
    expect(denied.classification).toBe("blocked");
    expect(mocks.execFileWrite).not.toHaveBeenCalled();
  });

  it("PERMISSION_PROFILES mirrors agent/permission-profiles.json", () => {
    const profilesData = loadPermissionProfiles();
    expect(PERMISSION_PROFILES).toEqual(profilesData.profiles);
  });
});

describe("WP-13 secure email (draft -> approval -> send)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies email_draft as safe and email_send as needs_approval", () => {
    expect(classifyToolCall({ action: "email_draft", params: { to: "a@example.com", body: "hi" } }).classification).toBe(
      "safe"
    );
    expect(classifyToolCall({ action: "email_send", params: { draft_id: "abc" } }).classification).toBe(
      "needs_approval"
    );
  });

  it("email_send is always blocked under read_only/research profiles, never allowed without approval", () => {
    for (const profile of ["read_only", "research"] as const) {
      expect(
        resolveToolDecision({ action: "email_send", params: { draft_id: "abc" } }, profile).classification
      ).toBe("blocked");
    }
    for (const profile of ["dev", "admin"] as const) {
      expect(
        resolveToolDecision({ action: "email_send", params: { draft_id: "abc" } }, profile).classification
      ).toBe("needs_approval");
    }
  });

  it("dispatches email_draft through picoclaw with a base64-encoded body", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { draft_id: "d1", to: "a@example.com", subject: "Hi", body: "hello", status: "draft" },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({
      action: "email_draft",
      params: { to: "a@example.com", subject: "Hi", body: "hello" },
    });

    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["email-draft", "--to", "a@example.com", "--subject", "Hi", "--body-b64", btoa("hello")],
      parseJson: true,
    });
  });

  it("blocks email_send without approval, and dispatches with picoclaw once approved", async () => {
    const denied = await dispatchTool({ action: "email_send", params: { draft_id: "d1" } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { sent: true, draft_id: "d1", to: "a@example.com", subject: "Hi" },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "email_send", params: { draft_id: "d1" } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["email-send", "--draft-id", "d1"],
      parseJson: true,
    });
  });
});

describe("WP-14 project management (task_update, project_report)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies task_update as needs_approval and project_report as safe", () => {
    expect(classifyToolCall({ action: "task_update", params: { task_ids: [1] } }).classification).toBe(
      "needs_approval"
    );
    expect(classifyToolCall({ action: "project_report", params: {} }).classification).toBe("safe");
  });

  it("blocks task_update without approval, dispatches to picoclaw once approved", async () => {
    const denied = await dispatchTool({ action: "task_update", params: { task_ids: [1], priority: 5 } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { updated_count: 1, failed_count: 0, results: [{ id: 1, updated: true }] },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "task_update", params: { task_ids: [1], priority: 5 } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["task-update-batch", "--task-ids-json", "[1]", "--priority", "5"],
      parseJson: true,
    });
  });

  it("task_update forwards a due_date_shift_days postpone-by-a-week request", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { updated_count: 2, failed_count: 0, results: [] },
      raw: "",
      error: null,
    });

    await dispatchTool(
      { action: "task_update", params: { task_ids: [1, 2], due_date_shift_days: 7 } },
      { allowNeedsApproval: true }
    );

    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["task-update-batch", "--task-ids-json", "[1,2]", "--due-date-shift-days", "7"],
      parseJson: true,
    });
  });

  it("dispatches project_report to picoclaw, with an optional project id", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { report_markdown: "# Status Report", open_task_count: 0, done_task_count: 0, session_count: 0, vikunja_configured: true },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({ action: "project_report", params: { project_id: "5" } });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["project-report", "--project", "5"],
      parseJson: true,
    });
  });
});

describe("WP-11 data analysis tools (data_read, data_stats, data_plot)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies data_read/data_stats as safe and data_plot as needs_approval", () => {
    expect(classifyToolCall({ action: "data_read", params: { path: "C:/toneclaw/data.csv" } }).classification).toBe(
      "safe"
    );
    expect(classifyToolCall({ action: "data_stats", params: { path: "C:/toneclaw/data.csv" } }).classification).toBe(
      "safe"
    );
    expect(
      classifyToolCall({ action: "data_plot", params: { path: "d.csv", out_path: "C:/toneclaw/out.svg" } })
        .classification
    ).toBe("needs_approval");
  });

  it("blocks data_read/data_stats reading sensitive system paths, and data_plot writing to one", () => {
    expect(
      classifyToolCall({ action: "data_read", params: { path: "C:/Windows/System32/hosts" } }).classification
    ).toBe("blocked");
    expect(classifyToolCall({ action: "data_stats", params: { path: "/etc/shadow" } }).classification).toBe(
      "blocked"
    );
    expect(
      classifyToolCall({ action: "data_plot", params: { path: "d.csv", out_path: "C:/Windows/out.svg" } })
        .classification
    ).toBe("blocked");
  });

  it("dispatches data_read to picoclaw with optional format/table/sheet/max_rows", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { format: "csv", row_count: 2, columns: ["a", "b"], schema: {}, sample: [] },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({
      action: "data_read",
      params: { path: "data.csv", sample_rows: 5, max_rows: 1000 },
    });

    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["data-read", "--path", "data.csv", "--sample-rows", "5", "--max-rows", "1000"],
      parseJson: true,
    });
  });

  it("dispatches data_stats to picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { format: "csv", row_count: 3, columns: {} },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({ action: "data_stats", params: { path: "data.csv", table: "readings" } });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["data-stats", "--path", "data.csv", "--table", "readings"],
      parseJson: true,
    });
  });

  it("blocks data_plot without approval, dispatches to picoclaw once approved", async () => {
    const denied = await dispatchTool({
      action: "data_plot",
      params: { path: "data.csv", x_key: "x", y_key: "y", out_path: "plot.svg" },
    });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { path: "plot.svg", generator_script: "plot.py", backend: "svg-fallback", points: 5 },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "data_plot", params: { path: "data.csv", x_key: "x", y_key: "y", out_path: "plot.svg", title: "T" } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["data-plot", "--path", "data.csv", "--x-key", "x", "--y-key", "y", "--out-path", "plot.svg", "--title", "T"],
      parseJson: true,
    });
  });
});

describe("WP-08 batch file automation (fs_scan, fs_plan, fs_apply, fs_undo)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies fs_scan/fs_plan as safe and fs_apply/fs_undo as needs_approval", () => {
    expect(classifyToolCall({ action: "fs_scan", params: { root: "C:/toneclaw/dl" } }).classification).toBe("safe");
    expect(
      classifyToolCall({ action: "fs_plan", params: { root: "C:/toneclaw/dl", action: "organize_by_extension" } })
        .classification
    ).toBe("safe");
    expect(classifyToolCall({ action: "fs_apply", params: { manifest_id: "fsplan_x" } }).classification).toBe(
      "needs_approval"
    );
    expect(classifyToolCall({ action: "fs_undo", params: { manifest_id: "fsplan_x" } }).classification).toBe(
      "needs_approval"
    );
  });

  it("blocks fs_scan/fs_plan touching sensitive system roots", () => {
    expect(classifyToolCall({ action: "fs_scan", params: { root: "C:/Windows/System32" } }).classification).toBe(
      "blocked"
    );
    expect(
      classifyToolCall({ action: "fs_plan", params: { root: "/etc", action: "delete" } }).classification
    ).toBe("blocked");
  });

  it("dispatches fs_scan to picoclaw with optional extension/name_pattern filters", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { root: "C:/toneclaw/dl", file_count: 2, total_size_bytes: 10, by_extension: {}, files: [] },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({
      action: "fs_scan",
      params: { root: "C:/toneclaw/dl", extensions: ["txt", "csv"], name_pattern: "report_*" },
    });

    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["fs-scan", "--root", "C:/toneclaw/dl", "--extension", "txt", "--extension", "csv", "--name-pattern", "report_*"],
      parseJson: true,
    });
  });

  it("dispatches fs_plan to picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { id: "fsplan_abc", status: "planned", ops: [] },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({
      action: "fs_plan",
      params: { root: "C:/toneclaw/dl", action: "compress", compress_dest: "C:/toneclaw/dl/archive.zip" },
    });

    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["fs-plan", "--root", "C:/toneclaw/dl", "--action", "compress", "--compress-dest", "C:/toneclaw/dl/archive.zip"],
      parseJson: true,
    });
  });

  it("blocks fs_apply without approval, dispatches to picoclaw once approved", async () => {
    const denied = await dispatchTool({ action: "fs_apply", params: { manifest_id: "fsplan_abc" } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { id: "fsplan_abc", status: "applied", applied_count: 3, failed_count: 0 },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "fs_apply", params: { manifest_id: "fsplan_abc", confirm_large_batch: true } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["fs-apply", "--manifest-id", "fsplan_abc", "--confirm-large-batch"],
      parseJson: true,
    });
  });

  it("blocks fs_undo without approval, dispatches to picoclaw once approved", async () => {
    const denied = await dispatchTool({ action: "fs_undo", params: { manifest_id: "fsplan_abc" } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { id: "fsplan_abc", status: "undone", undone_count: 3, undo_failed_count: 0 },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "fs_undo", params: { manifest_id: "fsplan_abc" } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["fs-undo", "--manifest-id", "fsplan_abc"],
      parseJson: true,
    });
  });
});

describe("WP-10 coding agent (git_status, repo_search, git_branch, git_commit)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies git_status/repo_search as safe and git_branch/git_commit as needs_approval", () => {
    expect(classifyToolCall({ action: "git_status", params: {} }).classification).toBe("safe");
    expect(classifyToolCall({ action: "repo_search", params: { pattern: "TODO" } }).classification).toBe("safe");
    expect(classifyToolCall({ action: "git_branch", params: { task_id: "abc" } }).classification).toBe(
      "needs_approval"
    );
    expect(classifyToolCall({ action: "git_commit", params: { message: "fix" } }).classification).toBe(
      "needs_approval"
    );
  });

  it("repo_search omitting path is safe (searches the whole project), but a blocked path is not", () => {
    expect(classifyToolCall({ action: "repo_search", params: { pattern: "TODO" } }).classification).toBe("safe");
    expect(
      classifyToolCall({ action: "repo_search", params: { pattern: "TODO", path: "C:/Windows/System32" } })
        .classification
    ).toBe("blocked");
  });

  it("blocks git_branch/git_commit missing their required field", () => {
    expect(classifyToolCall({ action: "git_branch", params: {} }).classification).toBe("blocked");
    expect(classifyToolCall({ action: "git_commit", params: {} }).classification).toBe("blocked");
  });

  it("dispatches git_status to picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { branch: "main", changes: [], clean: true },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({ action: "git_status", params: {} });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({ bin: "picoclaw", args: ["git-status"], parseJson: true });
  });

  it("dispatches repo_search to picoclaw with optional path/max_results", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { matches: [], truncated: false, backend: "ripgrep" },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({
      action: "repo_search",
      params: { pattern: "TODO", path: "src", max_results: 50 },
    });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["repo-search", "--pattern", "TODO", "--path", "src", "--max-results", "50"],
      parseJson: true,
    });
  });

  it("blocks git_branch without approval, dispatches to picoclaw once approved", async () => {
    const denied = await dispatchTool({ action: "git_branch", params: { task_id: "fix-red-test" } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { created: true, branch: "task/fix-red-test" },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "git_branch", params: { task_id: "fix-red-test" } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["git-branch", "--task-id", "fix-red-test"],
      parseJson: true,
    });
  });

  it("blocks git_commit without approval, dispatches to picoclaw once approved, and never passes push", async () => {
    const denied = await dispatchTool({ action: "git_commit", params: { message: "fix" } });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { committed: true, sha: "abc1234", message: "fix\n\nTask: fix-red-test" },
      raw: "",
      error: null,
    });

    const approved = await dispatchTool(
      { action: "git_commit", params: { message: "fix", task_id: "fix-red-test" } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    const lastCallArgs = mocks.execTool.mock.calls[mocks.execTool.mock.calls.length - 1][0];
    expect(lastCallArgs.args).not.toContain("push");
    expect(lastCallArgs).toEqual({
      bin: "picoclaw",
      args: ["git-commit", "--message", "fix", "--task-id", "fix-red-test"],
      parseJson: true,
    });
  });
});

describe("WP-12 document operations (pdf_extract, excel_edit, word_edit, doc_compare)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("classifies pdf_extract/doc_compare as safe and excel_edit/word_edit as needs_approval", () => {
    expect(classifyToolCall({ action: "pdf_extract", params: { path: "C:/toneclaw/paper.pdf" } }).classification).toBe(
      "safe"
    );
    expect(
      classifyToolCall({ action: "doc_compare", params: { path_a: "a.txt", path_b: "b.txt" } }).classification
    ).toBe("safe");
    expect(
      classifyToolCall({ action: "excel_edit", params: { path: "book.xlsx", operations: [] } }).classification
    ).toBe("needs_approval");
    expect(
      classifyToolCall({ action: "word_edit", params: { path: "doc.docx", operations: [] } }).classification
    ).toBe("needs_approval");
  });

  it("blocks pdf_extract/doc_compare reading sensitive system paths, and excel_edit/word_edit writing to one", () => {
    expect(
      classifyToolCall({ action: "pdf_extract", params: { path: "C:/Windows/System32/hosts" } }).classification
    ).toBe("blocked");
    expect(
      classifyToolCall({ action: "doc_compare", params: { path_a: "a.txt", path_b: "C:/Windows/b.txt" } })
        .classification
    ).toBe("blocked");
    expect(
      classifyToolCall({ action: "excel_edit", params: { path: "C:/Windows/book.xlsx" } }).classification
    ).toBe("blocked");
    expect(
      classifyToolCall({ action: "word_edit", params: { path: "C:/Windows/doc.docx" } }).classification
    ).toBe("blocked");
  });

  it("dispatches pdf_extract to picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { page_count: 2, pages: [], extractor: "pdfplumber" },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({ action: "pdf_extract", params: { path: "paper.pdf" } });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["pdf-extract", "--path", "paper.pdf"],
      parseJson: true,
    });
  });

  it("dispatches doc_compare to picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { identical: false, added: 1, removed: 1, diff: [] },
      raw: "",
      error: null,
    });

    const result = await dispatchTool({ action: "doc_compare", params: { path_a: "a.txt", path_b: "b.txt" } });
    expect(result.error).toBeUndefined();
    expect(mocks.execTool).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["doc-compare", "--path-a", "a.txt", "--path-b", "b.txt"],
      parseJson: true,
    });
  });

  it("blocks excel_edit without approval, dispatches base64-encoded operations to picoclaw once approved", async () => {
    const denied = await dispatchTool({
      action: "excel_edit",
      params: { path: "book.xlsx", operations: [{ op: "set_cell", cell: "A1", value: "x" }] },
    });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { path: "book.xlsx", backup_path: "book.xlsx.bak", applied: 1, errors: [] },
      raw: "",
      error: null,
    });

    const operations = [{ op: "set_cell", cell: "A1", value: "x" }];
    const approved = await dispatchTool(
      { action: "excel_edit", params: { path: "book.xlsx", operations } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    const lastCallArgs = mocks.execTool.mock.calls[mocks.execTool.mock.calls.length - 1][0];
    expect(lastCallArgs.bin).toBe("picoclaw");
    expect(lastCallArgs.args[0]).toBe("excel-edit");
    expect(lastCallArgs.args).toContain("--path");
    expect(lastCallArgs.args).toContain("book.xlsx");
    const b64Index = lastCallArgs.args.indexOf("--operations-b64") + 1;
    const decoded = JSON.parse(Buffer.from(lastCallArgs.args[b64Index], "base64").toString("utf-8"));
    expect(decoded).toEqual(operations);
  });

  it("blocks word_edit without approval, dispatches base64-encoded operations to picoclaw once approved", async () => {
    const denied = await dispatchTool({
      action: "word_edit",
      params: { path: "doc.docx", operations: [{ op: "add_paragraph", text: "hi" }] },
    });
    expect((denied.error ?? "").toLowerCase()).toContain("approval");
    expect(mocks.execTool).not.toHaveBeenCalled();

    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { path: "doc.docx", backup_path: "doc.docx.bak", applied: 1, errors: [] },
      raw: "",
      error: null,
    });

    const operations = [{ op: "add_paragraph", text: "hi" }];
    const approved = await dispatchTool(
      { action: "word_edit", params: { path: "doc.docx", operations } },
      { allowNeedsApproval: true }
    );
    expect(approved.error).toBeUndefined();
    const lastCallArgs = mocks.execTool.mock.calls[mocks.execTool.mock.calls.length - 1][0];
    expect(lastCallArgs.bin).toBe("picoclaw");
    expect(lastCallArgs.args[0]).toBe("word-edit");
    const b64Index = lastCallArgs.args.indexOf("--operations-b64") + 1;
    const decoded = JSON.parse(Buffer.from(lastCallArgs.args[b64Index], "base64").toString("utf-8"));
    expect(decoded).toEqual(operations);
  });
});
