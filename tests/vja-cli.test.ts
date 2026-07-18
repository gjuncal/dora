import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ExecResult } from "@/lib/cli/executor";

const { execToolMock } = vi.hoisted(() => ({
  execToolMock: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: execToolMock,
}));

import { updateTask } from "@/lib/cli/vja";

describe("vja cli wrapper: updateTask (WP-14)", () => {
  beforeEach(() => {
    execToolMock.mockReset();
  });

  it("sends only the fields that were actually provided", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: true, data: { id: 42, title: "New title" } },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const ok = await updateTask(42, { title: "New title", priority: 5 });

    expect(ok).toBe(true);
    expect(execToolMock).toHaveBeenCalledWith({
      bin: "vja",
      args: ["update", "42", "--title", "New title", "--priority", "5"],
      parseJson: true,
    });
  });

  it("can mark a task done and clear its due date in one call", async () => {
    execToolMock.mockResolvedValue({ success: true, data: { ok: true }, raw: "", error: null } satisfies ExecResult);

    await updateTask(7, { done: true, dueDate: "" });

    expect(execToolMock).toHaveBeenCalledWith({
      bin: "vja",
      args: ["update", "7", "--due", "", "--done", "true"],
      parseJson: true,
    });
  });

  it("returns false when the sidecar reports failure", async () => {
    execToolMock.mockResolvedValue({ success: false, data: null, raw: "", error: "boom" } satisfies ExecResult);
    expect(await updateTask(1, { title: "x" })).toBe(false);
  });
});
