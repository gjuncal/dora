import { describe, expect, it, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({
  execTool: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: mocks.execTool,
}));

import { runEvalBaseline } from "@/lib/cli/evals";

describe("evals cli", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("runs the offline baseline through picoclaw", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { total: 2, passed: 2, failed: 0, pass_rate: 1 },
      raw: "",
      error: null,
    });

    const result = await runEvalBaseline();

    expect(result.success).toBe(true);
    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: [
        "eval",
        "baseline",
        "--cases",
        "agent/evals/routing_offline_baseline.jsonl",
        "--output",
        "docs/EVAL_BASELINE.md",
        "--mode",
        "offline",
      ],
      parseJson: true,
    });
  });

  it("returns baseline errors", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { total: 0, passed: 0, failed: 0, pass_rate: 0, error: "Missing --cases" },
      raw: "",
      error: null,
    });

    const result = await runEvalBaseline("");

    expect(result.success).toBe(false);
    expect(result.error).toBe("Missing --cases");
  });
});
