import { describe, expect, it } from "vitest";
import { createDoraJob, picoclawChunkToDoraEvent } from "@/lib/dora/contracts";
import { buildPicoclawChatArgs } from "@/lib/dora/picoclaw-adapter";
import { routeDoraJob } from "@/lib/dora/router";
import type { DoraNode } from "@/lib/dora/contracts";

const localNode: DoraNode = {
  nodeId: "dora-desktop",
  role: "local",
  capabilities: ["local_chat", "documents", "light_rag", "approvals"],
  status: "online",
  label: "Dora Desktop",
  lastHeartbeat: 1,
  metadata: {},
};

const gatewayNode: DoraNode = {
  nodeId: "notebook-gateway",
  role: "gateway",
  capabilities: ["telegram", "documents", "email", "calendar", "tasks", "external_api", "light_rag"],
  status: "online",
  label: "Notebook Gateway",
  lastHeartbeat: 1,
  metadata: {},
};

const workerNode: DoraNode = {
  nodeId: "desktop-worker",
  role: "worker",
  capabilities: ["local_llm", "gpu", "heavy_rag", "documents", "code_tasks"],
  status: "online",
  label: "Desktop Worker",
  lastHeartbeat: 1,
  metadata: {},
};

describe("Dora contracts", () => {
  it("creates a desktop job and maps Picoclaw chunks into Dora events", () => {
    const job = createDoraJob("ping", { role: "developer" });
    expect(job.version).toBe("1.0");
    expect(job.source).toBe("desktop");

    const event = picoclawChunkToDoraEvent({ type: "final", response: "pong", tier: 0 }, job.id);
    expect(event.jobId).toBe(job.id);
    expect(event.type).toBe("final");
    expect(event.source).toBe("picoclaw");
    expect(event.payload.response).toBe("pong");
  });

  it("builds Picoclaw chat args from a DoraJob", () => {
    const job = createDoraJob("hello", {
      role: "project-manager",
      metadata: {
        sessionId: "sess_1",
        maxMode: true,
        maxProvider: "gemini",
        modelProfile: "cheap_agent",
        noHistory: true,
      },
    });

    expect(buildPicoclawChatArgs(job)).toEqual([
      "chat",
      "--message",
      "hello",
      "--role",
      "project-manager",
      "--stream",
      "--session-id",
      "sess_1",
      "--max",
      "--max-provider",
      "gemini",
      "--model-profile",
      "cheap_agent",
      "--no-history",
    ]);
  });
});

describe("Dora router", () => {
  it("keeps simple desktop work local", () => {
    const job = createDoraJob("resuma minhas prioridades");
    const decision = routeDoraJob(job, { nodes: [localNode, gatewayNode] });

    expect(decision.target).toBe("local");
    expect(decision.nodeId).toBe("dora-desktop");
    expect(decision.decisionReason).toContain("Local Dora runtime");
  });

  it("routes Telegram jobs to the gateway", () => {
    const job = createDoraJob("crie um documento simples", {
      source: "telegram",
      requiredCapabilities: ["documents"],
    });
    const decision = routeDoraJob(job, { nodes: [localNode, gatewayNode] });

    expect(decision.target).toBe("gateway");
    expect(decision.nodeId).toBe("notebook-gateway");
  });

  it("routes heavy jobs to worker or queues them when no worker exists", () => {
    const job = createDoraJob("rode um RAG pesado com GPU", {
      requiredCapabilities: ["heavy_rag"],
    });
    expect(routeDoraJob(job, { nodes: [localNode, workerNode] }).target).toBe("worker");
    expect(routeDoraJob(job, { nodes: [localNode] }).target).toBe("queue");
  });

  it("adds approval and cost metadata for cloud fallback", () => {
    const job = createDoraJob("rode um RAG pesado com GPU", {
      requiredCapabilities: ["heavy_rag"],
    });
    const decision = routeDoraJob(job, { nodes: [localNode], cloudAvailable: true });

    expect(decision.target).toBe("cloud");
    expect(decision.requiredApprovals).toContain("cloud");
    expect(decision.estimatedCostUsd).toBeGreaterThan(0);
  });

  it("requires approvals for sensitive intent and capabilities", () => {
    const job = createDoraJob("execute no terminal npm test", {
      requiredCapabilities: ["shell"],
    });
    const decision = routeDoraJob(job, { nodes: [localNode] });

    expect(decision.requiredApprovals).toContain("shell");
    expect(decision.requiredApprovals).toContain("sensitive_intent");
  });
});
