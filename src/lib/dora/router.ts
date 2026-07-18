import type { DoraJob, DoraNode, DoraRouterDecision } from "./contracts";

const SENSITIVE_CAPABILITIES = new Set([
  "shell",
  "file_write",
  "apply_patch",
  "task_create",
  "email_send",
  "calendar_write",
  "cloud",
  "external_api",
]);

const WORKER_CAPABILITIES = new Set(["gpu", "heavy_rag", "fine_tuning", "local_llm_heavy", "code_tasks"]);
const DOCUMENT_CAPABILITIES = new Set(["documents", "email", "calendar", "tasks", "light_rag"]);
const HEAVY_RE = /\b(gpu|cuda|rtx|fine[-\s]?tuning|trein(?:o|ar)|rag pesado|large context|grande contexto|processamento pesado|benchmark|compile|build)\b/i;
const SENSITIVE_RE = /\b(shell|terminal|powershell|cmd|execute|executar|aplique|apply_patch|write file|salve|enviar email|send email|crie tarefa|task_create|cloud|max mode)\b/i;

function online(nodes: DoraNode[], role?: DoraNode["role"]): DoraNode[] {
  return nodes.filter((node) => (node.status === "online" || node.status === "busy") && (!role || node.role === role));
}

function nodeWithCapability(nodes: DoraNode[], capabilities: Set<string>): DoraNode | undefined {
  return online(nodes).find((node) => node.capabilities.some((capability) => capabilities.has(capability)));
}

function requiredApprovals(job: DoraJob): string[] {
  const approvals = new Set<string>();
  for (const capability of job.requiredCapabilities) {
    if (SENSITIVE_CAPABILITIES.has(capability)) approvals.add(capability);
  }
  if (job.approvalPolicy === "before_write" || job.approvalPolicy === "always") {
    approvals.add("policy");
  }
  if (SENSITIVE_RE.test(job.input)) {
    approvals.add("sensitive_intent");
  }
  return Array.from(approvals).sort();
}

export function routeDoraJob(
  job: DoraJob,
  options: { nodes?: DoraNode[]; cloudAvailable?: boolean } = {}
): DoraRouterDecision {
  const nodes = options.nodes ?? [];
  const approvals = requiredApprovals(job);
  const worker = nodeWithCapability(nodes, WORKER_CAPABILITIES);
  const gateway = online(nodes, "gateway")[0];
  const local = online(nodes, "local")[0];
  const needsWorker =
    job.requiredCapabilities.some((capability) => WORKER_CAPABILITIES.has(capability)) || HEAVY_RE.test(job.input);

  if (needsWorker) {
    if (worker) {
      return {
        jobId: job.id,
        target: "worker",
        nodeId: worker.nodeId,
        decisionReason: "Heavy capability requested and a worker is available.",
        requiredApprovals: approvals,
        fallbacks: job.fallbacks.length ? job.fallbacks : ["cloud", "queue"],
        estimatedCostUsd: 0,
      };
    }
    if (options.cloudAvailable) {
      return {
        jobId: job.id,
        target: "cloud",
        nodeId: "cloud",
        decisionReason: "Worker unavailable; cloud fallback is available for heavy work.",
        requiredApprovals: Array.from(new Set([...approvals, "cloud"])).sort(),
        fallbacks: job.fallbacks.length ? job.fallbacks : ["queue"],
        estimatedCostUsd: 0.02,
      };
    }
    return {
      jobId: job.id,
      target: "queue",
      nodeId: gateway?.nodeId ?? "",
      decisionReason: "Heavy work requested but no worker or approved cloud is available.",
      requiredApprovals: approvals,
      fallbacks: job.fallbacks.length ? job.fallbacks : ["worker", "cloud"],
      estimatedCostUsd: 0,
    };
  }

  if (job.source === "telegram" && gateway) {
    return {
      jobId: job.id,
      target: "gateway",
      nodeId: gateway.nodeId,
      decisionReason: "Telegram job can be handled by the always-on gateway.",
      requiredApprovals: approvals,
      fallbacks: job.fallbacks.length ? job.fallbacks : ["local", "cloud"],
      estimatedCostUsd: 0,
    };
  }

  if (job.source !== "desktop" && gateway && job.requiredCapabilities.some((capability) => DOCUMENT_CAPABILITIES.has(capability))) {
    return {
      jobId: job.id,
      target: "gateway",
      nodeId: gateway.nodeId,
      decisionReason: "Light document or organization task can run on the gateway.",
      requiredApprovals: approvals,
      fallbacks: job.fallbacks.length ? job.fallbacks : ["local"],
      estimatedCostUsd: 0,
    };
  }

  if (local) {
    return {
      jobId: job.id,
      target: "local",
      nodeId: local.nodeId,
      decisionReason: "Local Dora runtime is available and no heavy capability is required.",
      requiredApprovals: approvals,
      fallbacks: job.fallbacks.length ? job.fallbacks : ["gateway", "cloud"],
      estimatedCostUsd: 0,
    };
  }

  if (gateway) {
    return {
      jobId: job.id,
      target: "gateway",
      nodeId: gateway.nodeId,
      decisionReason: "Local app is unavailable; gateway can hold or execute the job.",
      requiredApprovals: approvals,
      fallbacks: job.fallbacks.length ? job.fallbacks : ["cloud"],
      estimatedCostUsd: 0,
    };
  }

  return {
    jobId: job.id,
    target: "queue",
    nodeId: "",
    decisionReason: "No Dora node is online; job should remain queued.",
    requiredApprovals: approvals,
    fallbacks: job.fallbacks.length ? job.fallbacks : ["local", "gateway"],
    estimatedCostUsd: 0,
  };
}
