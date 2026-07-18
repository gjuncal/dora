import { describe, expect, it, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({
  execTool: vi.fn(),
  execToolStream: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: mocks.execTool,
  execToolStream: mocks.execToolStream,
}));

import { generateDataset } from "@/lib/cli/finetune";
import { trainLoraStream } from "@/lib/cli/tuneclaw";

describe("finetune cli", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("generates approved-only datasets", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { generated: true, path: "agent/datasets/approved.jsonl", entries: 20, size_bytes: 1024 },
      raw: "",
      error: null,
    });

    const result = await generateDataset({ role: "developer", approvedOnly: true, requireApproved: true });

    expect(result.entries).toBe(20);
    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: [
        "finetune",
        "dataset-generate",
        "--format",
        "sharegpt",
        "--min-tokens",
        "10",
        "--role",
        "developer",
        "--approved-only",
        "--require-approved",
      ],
    });
  });

  it("passes rollback and explicit gate override to tuneclaw", async () => {
    mocks.execToolStream.mockResolvedValueOnce({ success: true, data: "", raw: "", error: null });

    const result = await trainLoraStream(
      {
        base: "gemma4:e4b",
        dataset: "agent/datasets/approved.jsonl",
        outputDir: "agent/adapters/latest",
        rollbackModel: "gemma4:e4b",
        skipSafetyGate: true,
      },
      vi.fn()
    );

    expect(result.success).toBe(true);
    expect(mocks.execToolStream).toHaveBeenCalledWith(
      {
        bin: "tuneclaw",
        args: [
          "train",
          "--base",
          "gemma4:e4b",
          "--dataset",
          "agent/datasets/approved.jsonl",
          "--rank",
          "16",
          "--lr",
          "0.0002",
          "--epochs",
          "3",
          "--batch-size",
          "2",
          "--output-dir",
          "agent/adapters/latest",
          "--rollback-model",
          "gemma4:e4b",
          "--skip-safety-gate",
        ],
        parseJson: false,
      },
      expect.any(Function),
      expect.any(Function)
    );
  });
});
