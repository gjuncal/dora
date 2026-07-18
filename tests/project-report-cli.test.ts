import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ExecResult } from "@/lib/cli/executor";

const { execToolMock } = vi.hoisted(() => ({
  execToolMock: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: execToolMock,
}));

import { generateProjectReport } from "@/lib/cli/project-report";

describe("project-report cli wrapper (WP-14)", () => {
  beforeEach(() => {
    execToolMock.mockReset();
  });

  it("maps the raw snake_case payload into camelCase", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: {
        report_markdown: "# Status Report\n\n- [#101] Write intro",
        project_id: "5",
        open_task_count: 3,
        done_task_count: 2,
        session_count: 4,
        vikunja_configured: true,
      },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const report = await generateProjectReport("5");

    expect(execToolMock).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["project-report", "--project", "5"],
      parseJson: true,
    });
    expect(report).toEqual({
      reportMarkdown: "# Status Report\n\n- [#101] Write intro",
      projectId: "5",
      openTaskCount: 3,
      doneTaskCount: 2,
      sessionCount: 4,
      vikunjaConfigured: true,
    });
  });

  it("omits --project when no project id is given", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: {
        report_markdown: "# Status Report",
        project_id: null,
        open_task_count: 0,
        done_task_count: 0,
        session_count: 0,
        vikunja_configured: false,
      },
      raw: "",
      error: null,
    } satisfies ExecResult);

    await generateProjectReport();
    expect(execToolMock).toHaveBeenCalledWith({ bin: "picoclaw", args: ["project-report"], parseJson: true });
  });

  it("returns null when the sidecar call fails", async () => {
    execToolMock.mockResolvedValue({ success: false, data: null, raw: "", error: "boom" } satisfies ExecResult);
    expect(await generateProjectReport()).toBeNull();
  });
});
