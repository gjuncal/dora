import { describe, expect, it } from "vitest";
import { createDoraTask, createDoraTaskStep, doraTaskFromRaw, doraTaskStepFromRaw } from "@/lib/dora/tasks";

describe("Dora task contracts (WP-05)", () => {
  it("creates a draft task with sensible defaults", () => {
    const task = createDoraTask("read a file then write a summary");
    expect(task.version).toBe("2.0");
    expect(task.status).toBe("draft");
    expect(task.project).toBe("general");
    expect(task.permissionProfile).toBe("dev");
    expect(task.steps).toEqual([]);
    expect(task.currentStepIndex).toBe(0);
  });

  it("rejects an empty goal", () => {
    expect(() => createDoraTask("   ")).toThrow("goal is required");
  });

  it("creates a step with sensible defaults", () => {
    const step = createDoraTaskStep("read package.json", { tool: "file_read", toolArgs: { path: "package.json" } });
    expect(step.status).toBe("pending");
    expect(step.tool).toBe("file_read");
    expect(step.approvalId).toBeNull();
    expect(step.result).toBeNull();
  });

  it("rejects an empty step description", () => {
    expect(() => createDoraTaskStep("")).toThrow("description is required");
  });

  it("maps a raw snake_case task payload (as returned by dora_gateway.py task status) to camelCase", () => {
    const raw = {
      id: "task_abc123",
      version: "2.0",
      goal: "do the thing",
      project: "mestrado",
      role: "material-scientist",
      permission_profile: "research",
      status: "blocked",
      current_step_index: 1,
      created_at: 1000,
      updated_at: 2000,
      metadata: { note: "x" },
      steps: [
        {
          id: "step_1",
          description: "read file",
          tool: "file_read",
          tool_args: { path: "a.txt" },
          status: "completed",
          result: { content: "hi" },
          approval_id: null,
          error: "",
          started_at: 1000,
          completed_at: 1500,
        },
        {
          id: "step_2",
          description: "write file",
          tool: "file_write",
          tool_args: { path: "b.txt" },
          status: "awaiting_approval",
          result: null,
          approval_id: "appr_xyz",
          started_at: 1600,
          completed_at: null,
        },
      ],
    };

    const task = doraTaskFromRaw(raw);

    expect(task.id).toBe("task_abc123");
    expect(task.project).toBe("mestrado");
    expect(task.permissionProfile).toBe("research");
    expect(task.currentStepIndex).toBe(1);
    expect(task.metadata).toEqual({ note: "x" });
    expect(task.steps).toHaveLength(2);
    expect(task.steps[0].result).toEqual({ content: "hi" });
    expect(task.steps[1].approvalId).toBe("appr_xyz");
    expect(task.steps[1].status).toBe("awaiting_approval");
  });

  it("maps a raw step with missing optional fields to safe defaults", () => {
    const step = doraTaskStepFromRaw({ id: "s1", description: "d", tool: "", status: "pending" });
    expect(step.toolArgs).toEqual({});
    expect(step.result).toBeNull();
    expect(step.approvalId).toBeNull();
    expect(step.error).toBeUndefined();
    expect(step.startedAt).toBeNull();
    expect(step.completedAt).toBeNull();
  });

  it("round-trips through raw JSON (as if serialized over execTool/JSON.stringify)", () => {
    const original = createDoraTask("goal", {
      project: "dev",
      steps: [createDoraTaskStep("step one", { tool: "shell", toolArgs: { command: "echo hi" } })],
    });
    const raw = JSON.parse(
      JSON.stringify({
        ...original,
        permission_profile: original.permissionProfile,
        current_step_index: original.currentStepIndex,
        created_at: original.createdAt,
        updated_at: original.updatedAt,
        steps: original.steps.map((s) => ({
          ...s,
          tool_args: s.toolArgs,
          approval_id: s.approvalId,
          started_at: s.startedAt,
          completed_at: s.completedAt,
        })),
      })
    );

    const restored = doraTaskFromRaw(raw);
    expect(restored.goal).toBe("goal");
    expect(restored.steps[0].tool).toBe("shell");
    expect(restored.steps[0].toolArgs).toEqual({ command: "echo hi" });
  });
});
