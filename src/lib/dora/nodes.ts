import type { DoraNode } from "./contracts";
import type { ToolStatus } from "@/lib/hooks/use-tool-status";

export function buildLocalDoraNodes(input: {
  tools: ToolStatus[];
  offlineMode: boolean;
  gatewayOnline?: boolean;
  workerOnline?: boolean;
  cloudConfigured?: boolean;
}): DoraNode[] {
  const picoclaw = input.tools.find((tool) => tool.name === "picoclaw");
  const localOnline = Boolean(picoclaw?.installed);
  return [
    {
      nodeId: "dora-desktop",
      role: "local",
      capabilities: ["local_chat", "documents", "light_rag", "tools", "approvals"],
      status: localOnline ? "online" : "offline",
      label: "Dora Desktop",
      lastHeartbeat: Date.now(),
      metadata: { runtime: "picoclaw", version: picoclaw?.version ?? "", localAiReady: !input.offlineMode },
    },
    {
      nodeId: "notebook-gateway",
      role: "gateway",
      capabilities: ["telegram", "documents", "email", "calendar", "tasks", "external_api", "light_rag"],
      status: input.gatewayOnline ? "online" : "offline",
      label: "Notebook Gateway",
      lastHeartbeat: input.gatewayOnline ? Date.now() : 0,
      metadata: {},
    },
    {
      nodeId: "desktop-worker",
      role: "worker",
      capabilities: ["local_llm", "gpu", "heavy_rag", "documents", "code_tasks"],
      status: input.workerOnline ? "online" : "offline",
      label: "Desktop Worker",
      lastHeartbeat: input.workerOnline ? Date.now() : 0,
      metadata: {},
    },
    {
      nodeId: "cloud",
      role: "cloud",
      capabilities: ["external_api", "cloud"],
      status: input.cloudConfigured ? "online" : "unknown",
      label: "Cloud Fallback",
      lastHeartbeat: 0,
      metadata: {},
    },
  ];
}
