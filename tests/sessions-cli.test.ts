import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ExecResult } from "@/lib/cli/executor";

const { execToolMock } = vi.hoisted(() => ({
  execToolMock: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: execToolMock,
}));

import { createSession, deleteSession, getSession, listSessions } from "@/lib/cli/sessions";

describe("sessions cli wrappers", () => {
  beforeEach(() => {
    execToolMock.mockReset();
  });

  it("maps listSessions payload into UI model", async () => {
    execToolMock.mockResolvedValue({
      success: true,
      data: [
        {
          id: "sess_1",
          title: "Chat A",
          role: "developer",
          created_at: 10,
          updated_at: 20,
        },
      ],
      raw: "",
      error: null,
    } satisfies ExecResult);

    const sessions = await listSessions("developer", 5);
    expect(sessions).toEqual([
      {
        id: "sess_1",
        title: "Chat A",
        role: "developer",
        createdAt: 10,
        updatedAt: 20,
      },
    ]);
  });

  it("returns null/false when sidecar reports failure", async () => {
    execToolMock.mockResolvedValue({
      success: false,
      data: null,
      raw: "err",
      error: "err",
    } satisfies ExecResult);

    expect(await createSession("developer")).toBeNull();
    expect(await getSession("missing")).toBeNull();
    expect(await deleteSession("missing")).toBe(false);
  });
});
