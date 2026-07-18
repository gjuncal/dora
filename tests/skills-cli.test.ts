import { describe, expect, it, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({
  execTool: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: mocks.execTool,
}));

import {
  listSkillDrafts,
  promoteSkillDraft,
  rejectSkillDraft,
} from "@/lib/cli/skills";

describe("skills cli", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("lists draft skills", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: [{ id: "release-audit", name: "Release Audit", agentRole: "developer", description: "" }],
      raw: "",
      error: null,
    });

    const drafts = await listSkillDrafts("developer");

    expect(drafts).toHaveLength(1);
    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["skills", "drafts", "--role", "developer", "--json"],
      parseJson: true,
    });
  });

  it("promotes draft skills", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { promoted: true, status: "promoted" },
      raw: "",
      error: null,
    });

    const result = await promoteSkillDraft("developer", "release-audit");

    expect(result.success).toBe(true);
    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["skills", "promote", "--role", "developer", "--id", "release-audit", "--json"],
    });
  });

  it("rejects draft skills and returns status errors", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { rejected: false, status: "missing_draft" },
      raw: "",
      error: null,
    });

    const result = await rejectSkillDraft("developer", "missing");

    expect(result.success).toBe(false);
    expect(result.error).toBe("missing_draft");
    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["skills", "reject", "--role", "developer", "--id", "missing", "--json"],
    });
  });
});
