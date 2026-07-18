import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ExecResult } from "@/lib/cli/executor";

const { execToolMock } = vi.hoisted(() => ({
  execToolMock: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: execToolMock,
}));

import {
  approveTaskStep,
  cancelTask,
  createTask,
  denyTaskStep,
  getTaskStatus,
  listTasks,
  planTask,
  resumeTask,
  runTask,
} from "@/lib/cli/dora-tasks";

const RAW_TASK = {
  id: "task_abc",
  version: "2.0",
  goal: "read then write",
  project: "general",
  role: "developer",
  permission_profile: "dev",
  status: "planned",
  steps: [],
  current_step_index: 0,
  created_at: 1000,
  updated_at: 1000,
  metadata: {},
};

describe("dora-tasks cli wrappers", () => {
  beforeEach(() => {
    execToolMock.mockReset();
  });

  it("createTask calls task-create with the right args and maps the result", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: true, task: RAW_TASK },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const task = await createTask("read then write", { project: "mestrado", role: "developer", profile: "dev" });

    expect(execToolMock).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["task-create", "--goal", "read then write", "--project", "mestrado", "--role", "developer", "--profile", "dev"],
      parseJson: true,
    });
    expect(task?.id).toBe("task_abc");
    expect(task?.permissionProfile).toBe("dev");
  });

  it("createTask returns null when the sidecar reports failure", async () => {
    execToolMock.mockResolvedValue({ success: false, data: null, raw: "", error: "boom" } satisfies ExecResult);
    expect(await createTask("goal")).toBeNull();
  });

  it("planTask sends a manual steps JSON array when provided", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: true, task: { ...RAW_TASK, steps: [{ id: "s1", description: "read", tool: "file_read", tool_args: {}, status: "pending" }] } },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const steps = [{ description: "read", tool: "file_read", tool_args: { path: "a.txt" } }];
    const { task } = await planTask("task_abc", steps);

    expect(execToolMock).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["task-plan", "task_abc", "--steps-json", JSON.stringify(steps)],
      parseJson: true,
    });
    expect(task?.steps).toHaveLength(1);
  });

  it("planTask omits --steps-json to use the LLM planner", async () => {
    execToolMock.mockResolvedValue({ success: true, data: { ok: true, task: RAW_TASK }, raw: "", error: null } satisfies ExecResult);
    await planTask("task_abc");
    expect(execToolMock).toHaveBeenCalledWith({ bin: "picoclaw", args: ["task-plan", "task_abc"], parseJson: true });
  });

  it("planTask surfaces the error message on failure", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: false, error: "Planner failed to produce a valid plan" },
      raw: "",
      error: null,
    } satisfies ExecResult);
    const { task, error } = await planTask("task_abc");
    expect(task).toBeNull();
    expect(error).toBe("Planner failed to produce a valid plan");
  });

  it("runTask and resumeTask call the matching subcommands", async () => {
    execToolMock.mockResolvedValue({ success: true, data: { ok: true, task: RAW_TASK }, raw: "", error: null } satisfies ExecResult);

    await runTask("task_abc");
    expect(execToolMock).toHaveBeenLastCalledWith({ bin: "picoclaw", args: ["task-run", "task_abc"], parseJson: true });

    await resumeTask("task_abc");
    expect(execToolMock).toHaveBeenLastCalledWith({ bin: "picoclaw", args: ["task-resume", "task_abc"], parseJson: true });
  });

  it("getTaskStatus returns task and events", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: true, task: RAW_TASK, events: [{ type: "task_created" }] },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const result = await getTaskStatus("task_abc");
    expect(result.task?.id).toBe("task_abc");
    expect(result.events).toEqual([{ type: "task_created" }]);
  });

  it("listTasks maps every task in the response", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: { ok: true, tasks: [RAW_TASK, { ...RAW_TASK, id: "task_def" }] },
      raw: "",
      error: null,
    } satisfies ExecResult);

    const tasks = await listTasks({ status: "planned", project: "general", limit: 10 });
    expect(execToolMock).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["task-list", "--status", "planned", "--project", "general", "--limit", "10"],
      parseJson: true,
    });
    expect(tasks.map((t) => t.id)).toEqual(["task_abc", "task_def"]);
  });

  it("listTasks returns an empty array on failure instead of throwing", async () => {
    execToolMock.mockResolvedValue({ success: false, data: null, raw: "", error: "boom" } satisfies ExecResult);
    expect(await listTasks()).toEqual([]);
  });

  it("cancelTask includes the reason when given", async () => {
    execToolMock.mockResolvedValue({ success: true, data: { ok: true, task: RAW_TASK }, raw: "", error: null } satisfies ExecResult);
    await cancelTask("task_abc", "no longer needed");
    expect(execToolMock).toHaveBeenCalledWith({
      bin: "picoclaw",
      args: ["task-cancel", "task_abc", "--reason", "no longer needed"],
      parseJson: true,
    });
  });

  it("approveTaskStep and denyTaskStep call the matching subcommands", async () => {
    execToolMock.mockResolvedValue({ success: true, data: { ok: true, task: RAW_TASK }, raw: "", error: null } satisfies ExecResult);

    await approveTaskStep("task_abc", "appr_1");
    expect(execToolMock).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["task-approve", "task_abc", "appr_1"],
      parseJson: true,
    });

    await denyTaskStep("task_abc", "appr_1", "not now");
    expect(execToolMock).toHaveBeenLastCalledWith({
      bin: "picoclaw",
      args: ["task-deny", "task_abc", "appr_1", "--reason", "not now"],
      parseJson: true,
    });
  });
});
