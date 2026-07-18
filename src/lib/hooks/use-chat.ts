"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { execToolStreamInteractive } from "@/lib/cli/executor";
import { execTool } from "@/lib/cli/executor";
import type { ExecResult, ExecStreamHandle } from "@/lib/cli/executor";
import { listSessions, getSession } from "@/lib/cli/sessions";
import type { Attachment, Message, ChatState, PendingToolApproval, CodeAssistantMode, Artifact, ExternalProvider } from "@/lib/types";
import { classifyToolCall, dispatchTool } from "@/lib/agent/tool-registry";
import type { ToolCall } from "@/lib/agent/tool-registry";
import { recordToolExecution } from "@/lib/agent/memory";
import { createDoraJob } from "@/lib/dora/contracts";
import { buildPicoclawChatArgs } from "@/lib/dora/picoclaw-adapter";
import { INITIAL_ROLE, shouldSuggestIde } from "@/lib/commands";
import { checkGpuAcceleration } from "@/lib/cli/ollama-manager";
import { getLowResourceMode, setLowResourceMode } from "@/lib/cli/low-resource";

/** Strip common hallucination artefacts the LLM may emit in streamed text. */
export function sanitizeResponse(text: string): string {
  text = text.replace(/\[(?:download|baixar|clique aqui|click here)[^\]]*\]\([^)]+\)/gi, "");
  text = text.replace(
    /(?:segue|aqui est[Ã¡a]|em anexo|attached|i've attached|segue em anexo)[^.]*?(?:arquivo|file|planilha|spreadsheet|document|download)[^.]*\.\s*/gi,
    ""
  );
  text = text.replace(
    /(?:procure|clique|click|press|tap)\s+(?:o |no |um |the )?(?:bot[Ã£a]o|button|link|[Ã­i]cone|icon)\s+(?:de |do |da )?(?:download|baixar|salvar|save)[^.]*\.\s*/gi,
    ""
  );
  text = text.replace(/\n{3,}/g, "\n\n");
  return text.trim();
}

export interface ParsedStreamBuffer {
  remaining: string;
  chunks: Array<{
    // Legacy / backwards-compat fields
    session_id?: string;
    response?: string;
    error?: string;
    tier?: number;
    provider?: string;
    code?: number;
    keepalive?: boolean;
    external?: boolean;
    // Etapa A/B: new typed event fields (event-contract.json v1.0)
    type?: "routed" | "thinking" | "tool_start" | "tool_result" | "approval_required" | "tool_blocked" | "escalating" | "loop_limit_reached" | "final";
    route?: string;
    tool?: string;
    args?: Record<string, unknown>;
    iteration?: number;
    output_preview?: string;
    success?: boolean;
    approval_id?: string;
    reason?: string;
    from_tier?: number;
    to_tier?: number;
    max?: number;
    iterations?: number;
    model?: string;
    agent_mode?: string;
    agentMode?: string;
    swarm_decision?: string;
    swarmDecision?: string;
    swarm_phase?: string;
    swarmPhase?: string;
    swarm_agent?: string;
    swarmAgent?: string;
    model_profile?: string;
    modelProfile?: string;
    estimated_cost_usd?: number;
    estimatedCostUsd?: number;
    result?: unknown;
  }>;
}

export function parseStreamBuffer(buffer: string): ParsedStreamBuffer {
  const lines = buffer.split("\n");
  const remaining = lines.pop() ?? "";
  const chunks: ParsedStreamBuffer["chunks"] = [];

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      chunks.push(JSON.parse(trimmed));
    } catch {
      // Ignore non-JSON lines from sidecar logs.
    }
  }

  return { remaining, chunks };
}

interface SendMessageOptions {
  isHidden?: boolean;
  toolLoopDepth?: number;
  skipRetrySnapshot?: boolean;
  isParseRetry?: boolean;
  attachments?: Attachment[];
}

const ROLE_KEY = "toneclaw-chat-role";
const MAX_KEY = "toneclaw-chat-max";
const WEB_SEARCH_KEY = "toneclaw-chat-web-search";
const MAX_PROVIDER_KEY = "toneclaw-chat-max-provider";
const MODE_KEY = "toneclaw-chat-assistant-mode";
const METRICS_KEY = "toneclaw-tool-metrics";
const STREAM_WATCHDOG_LOCAL_MS = 45000;
// Used when the local model is confirmed running CPU-only (no VRAM usage): prompt
// processing without GPU acceleration can take minutes even before the first token.
const STREAM_WATCHDOG_LOCAL_CPU_MS = 240000;
const STREAM_WATCHDOG_MAX_MS = 180000;
const TOOL_CALL_MAX_BYTES = 8192; // 8 KB — matches the limit documented in developer.md
const WATCHDOG_ESCALATION = "WATCHDOG_ESCALATION" as const;
const MAX_RUNTIME_MIN_VERSION = "0.2.0";
const MAX_TOOL_LOOP_DEPTH = 3;
const WRITE_TOOL_ACTIONS = new Set(["apply_patch", "file_write", "excel_create", "word_create", "excel_edit", "word_edit", "task_create"]);
const ARTIFACT_ACTION_HINTS = new Set(["plot_generate", "plot_interpret", "sim_parse", "git_diff", "run_tests", "apply_patch"]);
const ARTIFACT_CONTENT_MAX = 6000;
const TOOL_CALL_BLOCK_PATTERN = /(?:```[a-z]*\n?)?<<TOOL_CALL>>([\s\S]*?)<<\/TOOL_CALL>>(?:\n?```)?/g;
const TOOL_CALL_BLOCK_TEST = /<<TOOL_CALL>>[\s\S]*?<<\/TOOL_CALL>>/i;

function limitArtifactContent(input: string): string {
  if (input.length <= ARTIFACT_CONTENT_MAX) return input;
  return `${input.slice(0, ARTIFACT_CONTENT_MAX)}\n\n... [truncated ${input.length - ARTIFACT_CONTENT_MAX} chars]`;
}

function toolResultError(result: unknown): string | undefined {
  if (!result || typeof result !== "object") return undefined;
  const payload = result as Record<string, unknown>;
  return typeof payload.error === "string" && payload.error.trim() ? payload.error : undefined;
}

function inferArtifactType(path: string): Artifact["type"] {
  const normalized = path.toLowerCase();
  if (normalized.endsWith(".png") || normalized.endsWith(".svg")) return "chart";
  if (normalized.endsWith(".patch") || normalized.endsWith(".diff")) return "diff";
  if (normalized.endsWith(".py") || normalized.endsWith(".ts") || normalized.endsWith(".tsx") || normalized.endsWith(".md")) return "code";
  return "file";
}

function extractArtifacts(call: ToolCall, result: unknown): Artifact[] {
  if (!result || typeof result !== "object") return [];
  const payload = result as Record<string, unknown>;
  const artifacts: Artifact[] = [];
  const now = Date.now();

  const addArtifact = (artifact: Omit<Artifact, "id" | "createdAt">) => {
    artifacts.push({
      ...artifact,
      id: crypto.randomUUID(),
      createdAt: now,
    });
  };

  if (typeof payload.path === "string" && payload.path.trim()) {
    addArtifact({
      type: inferArtifactType(payload.path),
      title: `${call.action} output`,
      sourceTool: call.action,
      path: payload.path,
      metadata: payload,
    });
  }

  if (typeof payload.metadata_path === "string" && payload.metadata_path.trim()) {
    addArtifact({
      type: "file",
      title: `${call.action} metadata`,
      sourceTool: call.action,
      path: payload.metadata_path,
      metadata: payload,
    });
  }

  if (typeof payload.diff === "string" && payload.diff.trim()) {
    addArtifact({
      type: "diff",
      title: "Git diff",
      sourceTool: call.action,
      content: payload.diff,
      metadata: { line_count: payload.line_count, truncated: payload.truncated },
    });
  }

  if (call.action === "sim_parse" && payload.metrics && typeof payload.metrics === "object") {
    addArtifact({
      type: "table",
      title: "Simulation metrics",
      sourceTool: call.action,
      content: JSON.stringify(payload.metrics, null, 2),
      metadata: payload.metrics as Record<string, unknown>,
    });
  }

  if (call.action === "run_tests" && (payload.summary || payload.counts)) {
    addArtifact({
      type: "table",
      title: "Test summary",
      sourceTool: call.action,
      content: JSON.stringify({ summary: payload.summary, counts: payload.counts }, null, 2),
      metadata: payload,
    });
  }

  if (
    call.action === "shell" &&
    (typeof payload.stdout === "string" || typeof payload.stderr === "string" || payload.exit_code !== undefined)
  ) {
    const stdout = typeof payload.stdout === "string" ? payload.stdout.trim() : "";
    const stderr = typeof payload.stderr === "string" ? payload.stderr.trim() : "";
    const exitCode = payload.exit_code;
    const shellSummary = [
      exitCode !== undefined ? `exit_code: ${String(exitCode)}` : "",
      stdout ? `stdout:\n${stdout}` : "",
      stderr ? `stderr:\n${stderr}` : "",
    ]
      .filter(Boolean)
      .join("\n\n");

    addArtifact({
      type: "code",
      title: "Shell output",
      sourceTool: call.action,
      content: limitArtifactContent(shellSummary || JSON.stringify(payload, null, 2)),
      metadata: payload,
    });
  }

  if (
    artifacts.length === 0 &&
    ARTIFACT_ACTION_HINTS.has(call.action) &&
    Object.keys(payload).length > 0
  ) {
    addArtifact({
      type: "file",
      title: `${call.action} result`,
      sourceTool: call.action,
      content: JSON.stringify(payload, null, 2),
      metadata: payload,
    });
  }

  if (artifacts.length === 0 && Object.keys(payload).length > 0) {
    addArtifact({
      type: "file",
      title: `${call.action} result`,
      sourceTool: call.action,
      content: limitArtifactContent(JSON.stringify(payload, null, 2)),
      metadata: payload,
    });
  }

  return artifacts;
}

function pendingToolArtifact(call: ToolCall, id: string): Artifact {
  const path = typeof call.params?.path === "string" ? call.params.path : "";
  return {
    id,
    type: path ? inferArtifactType(path) : "file",
    title: `${call.action} running`,
    sourceTool: call.action,
    path: path || undefined,
    content: limitArtifactContent(JSON.stringify(call.params ?? {}, null, 2)),
    metadata: call.params,
    createdAt: Date.now(),
    status: "pending",
  };
}

function failedToolArtifact(call: ToolCall, error: string, result?: unknown, id?: string): Artifact {
  const path = typeof call.params?.path === "string" ? call.params.path : "";
  const content =
    result === undefined
      ? error
      : limitArtifactContent(JSON.stringify({ error, result }, null, 2));
  return {
    id: id ?? crypto.randomUUID(),
    type: path ? inferArtifactType(path) : "file",
    title: `${call.action} failed`,
    sourceTool: call.action,
    path: path || undefined,
    content,
    metadata: result && typeof result === "object" ? (result as Record<string, unknown>) : { error },
    createdAt: Date.now(),
    status: "failed",
    error,
  };
}

function decodeStoredToolResult(result: unknown): unknown {
  if (typeof result !== "string") return result;
  try {
    return JSON.parse(result);
  } catch {
    return { output_preview: result };
  }
}

function stripToolCallBlocks(content: string): string {
  TOOL_CALL_BLOCK_PATTERN.lastIndex = 0;
  return sanitizeResponse(content.replace(TOOL_CALL_BLOCK_PATTERN, "").trim());
}

function unverifiedToolCallArtifacts(content: string, timestamp: number): Artifact[] {
  const artifacts: Artifact[] = [];
  const pattern = new RegExp(TOOL_CALL_BLOCK_PATTERN);
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(content)) !== null) {
    const cleaned = match[1].trim().replace(/^```[a-z]*\n?/, "").replace(/\n?```$/, "");
    let call: ToolCall = { action: "tool_call", params: {} };
    try {
      const parsed = parseToolCallJSON(cleaned);
      const rawParams =
        parsed.params && typeof parsed.params === "object"
          ? parsed.params
          : parsed.arguments && typeof parsed.arguments === "object"
            ? parsed.arguments
            : {};
      call = {
        action: String(parsed.action ?? parsed.name ?? "tool_call"),
        params: rawParams as Record<string, unknown>,
      };
    } catch {
      // Keep generic call metadata when the archived block is malformed.
    }
    artifacts.push({
      ...failedToolArtifact(
        call,
        "No verified tool result was recorded for this archived TOOL_CALL.",
        { raw: cleaned.slice(0, 500) }
      ),
      title: `${call.action} not verified`,
      createdAt: timestamp,
    });
  }
  return artifacts;
}

function loadExternalProvider(): ExternalProvider {
  if (typeof window === "undefined") return "auto";
  const raw = localStorage.getItem(MAX_PROVIDER_KEY);
  if (raw === "codex" || raw === "openrouter" || raw === "gemini") return raw;
  return "auto";
}

function providerForMaxSelection(provider: ExternalProvider): "codex" | "openrouter" | "gemini" {
  if (provider === "codex" || provider === "gemini" || provider === "openrouter") {
    return provider;
  }
  return "codex";
}

function normalizeAgentRole(role: string): PendingToolApproval["agentRole"] {
  if (role === "matue" || role === "material-scientist" || role === "project-manager" || role === "developer") {
    return role;
  }
  return "developer";
}

interface PicoStatus {
  picoclaw?: string;
  max_mode_providers?: string[];
}

interface OpenClawOnboardResult {
  success: boolean;
  configured?: boolean;
  command?: string[];
  exit_code?: number;
  stdout?: string;
  stderr?: string;
  failure_code?: string;
  failure_reason?: string;
}

function compareSemver(a: string, b: string): number {
  const pa = a.split(".").map((x) => Number.parseInt(x, 10) || 0);
  const pb = b.split(".").map((x) => Number.parseInt(x, 10) || 0);
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i++) {
    const av = pa[i] ?? 0;
    const bv = pb[i] ?? 0;
    if (av > bv) return 1;
    if (av < bv) return -1;
  }
  return 0;
}

function validateMaxRuntime(status: PicoStatus | null): { compatible: boolean; reason?: string } {
  if (!status) {
    return { compatible: false, reason: "MAX indisponível: falha ao ler status do runtime." };
  }
  if (!status.picoclaw) {
    return { compatible: false, reason: "MAX indisponível: runtime sem campo de versão do picoclaw." };
  }
  if (compareSemver(status.picoclaw, MAX_RUNTIME_MIN_VERSION) < 0) {
    return {
      compatible: false,
      reason: `MAX indisponível: picoclaw ${status.picoclaw} é antigo. Requer >= ${MAX_RUNTIME_MIN_VERSION}.`,
    };
  }
  if (!Array.isArray(status.max_mode_providers) || status.max_mode_providers.length === 0) {
    return {
      compatible: false,
      reason: "MAX indisponível: runtime sem suporte a provedores externos (max_mode_providers ausente).",
    };
  }
  return { compatible: true };
}

function optionalString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value : undefined;
}

function optionalNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function inferSwarmAgent(response: string | undefined, explicit: string | undefined): string | undefined {
  if (explicit) return explicit;
  const lowered = (response ?? "").toLowerCase();
  if (lowered.includes("planner")) return "planner";
  if (lowered.includes("worker")) return "worker";
  if (lowered.includes("critic")) return "critic";
  return undefined;
}

// ── Tool-call metrics (localStorage) ─────────────────────────────────────────
interface ToolMetrics {
  detected: number;
  parsed_ok: number;
  parsed_fail: number;
  executed_ok: number;
  executed_fail: number;
}

function loadMetrics(): ToolMetrics {
  const defaults: ToolMetrics = { detected: 0, parsed_ok: 0, parsed_fail: 0, executed_ok: 0, executed_fail: 0 };
  if (typeof window === "undefined") return defaults;
  try {
    const raw = localStorage.getItem(METRICS_KEY);
    return raw ? { ...defaults, ...(JSON.parse(raw) as Partial<ToolMetrics>) } : defaults;
  } catch {
    return defaults;
  }
}

function bumpMetric(key: keyof ToolMetrics): void {
  if (typeof window === "undefined") return;
  const m = loadMetrics();
  m[key]++;
  try { localStorage.setItem(METRICS_KEY, JSON.stringify(m)); } catch {}
}

// ── Robust TOOL_CALL JSON parser ──────────────────────────────────────────────
/**
 * Attempt 1: strict JSON.parse.
 * Attempt 2: light normalization — smart quotes, trailing commas, raw newlines/tabs.
 */
export function parseToolCallJSON(raw: string): Record<string, unknown> {
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    const normalized = raw
      .replace(/[\u2018\u2019]/g, "'")
      .replace(/[\u201C\u201D]/g, '"')
      .replace(/,(\s*[}\]])/g, "$1")
      .replace(/([^\\])\n/g, "$1\\n")
      .replace(/([^\\])\t/g, "$1\\t");
    return JSON.parse(normalized) as Record<string, unknown>;
  }
}

/** Returns true when the request is code-related and should receive the code-workflow directive. */
function isCodeRequest(content: string): boolean {
  // English and Portuguese technical keywords
  return /\b(code|fix|refactor|debug|implement|patch|diff|test|function|class|module|script|api|git|commit|review|run|build|compile|codebase|bug|error|conserte|corrija|implemente|refatore|depure|aplique|execute|construa|revise|adicione|atualize|modifique|verifique|otimize|resolva|analise|simule|gere|crie|fa[çc]a|fun[cç][aã]o|classe|m[oó]dulo|erro|testes?)\b|\.(?:py|ts|js|tsx|jsx|sh|rs|go|rb|java|cpp|c|cs)\b/i.test(content);
}

export function buildModeDirective(mode: CodeAssistantMode): string {
  if (mode === "manual") {
    return [
      "[CODE_ASSISTANT_MODE=manual]",
      "Workflow required: plan -> propose unified diff -> suggest validation commands.",
      "Never execute apply_patch in manual mode.",
      "Use tools git_diff and run_tests for inspection/validation only.",
    ].join("\n");
  }
  if (mode === "auto") {
    return [
      "[CODE_ASSISTANT_MODE=auto]",
      "Workflow required: plan -> apply_patch -> run_tests -> summary.",
      "Before apply_patch, emit a short checkpoint rationale.",
      "Use unified diff format when calling apply_patch.",
    ].join("\n");
  }
  return [
    "[CODE_ASSISTANT_MODE=review]",
    "Return structured review with sections:",
    "1) Findings by severity (P0-P3)",
    "2) Risks",
    "3) Test gaps",
    "4) Recommended next steps",
    "Do not suggest unsafe writes unless explicitly requested.",
  ].join("\n");
}

export function buildWebSearchDirective(enabled: boolean): string {
  if (enabled) {
    return [
      "[WEB_SEARCH=enabled]",
      "You may use web_search for current or external facts, then web_fetch to inspect relevant public source URLs.",
      "Cite source URLs in the final answer when web tools are used.",
    ].join("\n");
  }
  return [
    "[WEB_SEARCH=disabled]",
    "Do not call web_search or web_fetch. If current web information is needed, say web search is disabled and ask the user to enable it.",
  ].join("\n");
}

export function useChat() {
  const [state, setState] = useState<ChatState>({
    messages: [],
    isLoading: false,
    activeRole: INITIAL_ROLE,
    ideSuggestion: null,
    isMax: false,
    isWebSearchEnabled: false,
    externalProvider: "auto",
    isOpenClawOnboarding: false,
    assistantMode: "manual",
    error: null,
    currentSessionId: null,
    sessions: [],
    pendingApprovals: [],
    loopStatus: null,
    steering: { readOnly: false, noShell: false },
  });

  const stateRef = useRef(state);
  const lastVisibleRequestRef = useRef<{ content: string; role: string } | null>(null);
  const lastFailedSessionRef = useRef<string | null>(null);
  const pendingEscalationRef = useRef<{ content: string; role: string; messageId: string } | null>(null);
  // WP-40 (mitigation M3): only auto-switch to low-resource mode once per session,
  // the first time we confirm the local model is running CPU-only.
  const cpuFallbackHandledRef = useRef(false);
  // Etapa B: ref to the active stream handle for writing approvals to stdin
  const streamHandleRef = useRef<ExecStreamHandle | null>(null);
  // WP-39 item 5: optional observer the IDE mode registers to sync open editor tabs
  // with agent tool-call outcomes. A ref (not state) so registering it never re-renders
  // /chat, and default no-op keeps it zero-cost when nothing is listening.
  const onToolResultRef = useRef<
    ((action: string, params: Record<string, unknown>, success: boolean, result: unknown) => void) | null
  >(null);
  const setToolResultObserver = useCallback(
    (fn: ((action: string, params: Record<string, unknown>, success: boolean, result: unknown) => void) | null) => {
      onToolResultRef.current = fn;
    },
    []
  );
  const maxRuntimeRef = useRef<{ checked: boolean; compatible: boolean; reason: string | null }>({
    checked: false,
    compatible: false,
    reason: null,
  });

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    // WP-40: the role is ALWAYS matue at boot — the persisted `toneclaw-chat-role`
    // pref is written for telemetry (see setRole) but never restored here.
    const isMax = typeof window !== "undefined" && localStorage.getItem(MAX_KEY) === "true";
    const isWebSearchEnabled = typeof window !== "undefined" && localStorage.getItem(WEB_SEARCH_KEY) === "true";
    const externalProvider = loadExternalProvider();
    const assistantMode =
      (typeof window !== "undefined" ? (localStorage.getItem(MODE_KEY) as CodeAssistantMode | null) : null) ??
      "manual";
    setState((prev) => ({ ...prev, isMax, isWebSearchEnabled, externalProvider, assistantMode }));
    listSessions().then((sessions) => {
      setState((prev) => ({ ...prev, sessions }));
    });
  }, []);

  const ensureMaxRuntimeCompatibility = useCallback(async (): Promise<boolean> => {
    if (maxRuntimeRef.current.checked) {
      return maxRuntimeRef.current.compatible;
    }

    const statusResult = await execTool<PicoStatus>({
      bin: "picoclaw",
      args: ["status"],
    });
    const verdict = validateMaxRuntime(statusResult.success ? (statusResult.data ?? null) : null);

    maxRuntimeRef.current = {
      checked: true,
      compatible: verdict.compatible,
      reason: verdict.reason ?? null,
    };

    if (!verdict.compatible) {
      setState((prev) => ({
        ...prev,
        isMax: false,
        error: verdict.reason ?? "MAX indisponível no runtime atual.",
      }));
      if (typeof window !== "undefined") {
        localStorage.setItem(MAX_KEY, "false");
      }
      return false;
    }

    return true;
  }, []);

  useEffect(() => {
    void ensureMaxRuntimeCompatibility();
  }, [ensureMaxRuntimeCompatibility]);

  const loadSessions = useCallback(async () => {
    const sessions = await listSessions();
    setState((prev) => ({ ...prev, sessions }));
  }, []);

  const appendSystemMessage = useCallback((message: Message) => {
    setState((prev) => ({ ...prev, messages: [...prev.messages, message] }));
  }, []);

  const runOpenClawCodexOnboard = useCallback(async () => {
    if (stateRef.current.isOpenClawOnboarding) return;

    setState((prev) => ({ ...prev, isOpenClawOnboarding: true, error: null }));
    appendSystemMessage({
      id: crypto.randomUUID(),
      role: "system",
      content: "[OpenClaw] Starting Codex authentication...",
      timestamp: Date.now(),
    });

    const result = await execTool<OpenClawOnboardResult>({
      bin: "picoclaw",
      args: ["openclaw", "onboard", "--auth-choice", "openai-codex"],
      parseJson: true,
    });

    const data = result.data;
    const success = result.success && !!data?.success;
    const output = [
      data?.stdout ? `stdout:\n${data.stdout}` : "",
      data?.stderr ? `stderr:\n${data.stderr}` : "",
      !success && (data?.failure_reason || result.error)
        ? `reason: ${data?.failure_reason ?? result.error}`
        : "",
    ].filter(Boolean).join("\n\n");
    const command = data?.command?.join(" ") ?? "openclaw onboard --auth-choice openai-codex";

    appendSystemMessage({
      id: crypto.randomUUID(),
      role: "system",
      content: [
        success
          ? `[OpenClaw] Codex authentication finished: ${command}`
          : `[OpenClaw] Codex authentication failed: ${command}`,
        output,
      ].filter(Boolean).join("\n\n"),
      timestamp: Date.now(),
    });

    setState((prev) => ({
      ...prev,
      isOpenClawOnboarding: false,
      error: success ? null : (data?.failure_reason ?? result.error ?? "OpenClaw onboarding failed"),
    }));
  }, [appendSystemMessage]);

  const executeToolCall = useCallback(
    async (call: ToolCall, opts?: { allowNeedsApproval?: boolean }): Promise<{ resultText: string; success: boolean }> => {
      const toolResult = await dispatchTool(call, opts);

      const payloadError = toolResultError(toolResult.result);
      const success = !toolResult.error && !payloadError;
      const errorText = toolResult.error ?? payloadError;
      const exitCode = success ? 0 : 1;
      const outputStr = errorText ?? JSON.stringify(toolResult.result ?? "");
      const cmdStr = typeof call.params?.command === "string" ? call.params.command : "";
      recordToolExecution(call.action, exitCode, outputStr, cmdStr).catch(() => {});
      bumpMetric(success ? "executed_ok" : "executed_fail");
      onToolResultRef.current?.(call.action, call.params, success, toolResult.result);

      const resultText = !success
        ? `[Tool: ${call.action}] Error: ${errorText ?? "Tool failed"}`
        : `[Tool: ${call.action}]\n${JSON.stringify(toolResult.result, null, 2)}`;
      const artifacts = success
        ? extractArtifacts(call, toolResult.result)
        : [failedToolArtifact(call, errorText ?? "Tool failed", toolResult.result)];

      appendSystemMessage({
        id: crypto.randomUUID(),
        role: "system",
        content: resultText,
        timestamp: Date.now(),
        toolCall: call,
        toolResult: resultText,
        artifacts,
      });

      return { resultText, success };
    },
    [appendSystemMessage]
  );

  const loadSession = useCallback(async (sessionId: string) => {
    const data = await getSession(sessionId);
    if (!data) {
      lastFailedSessionRef.current = sessionId;
      setState((prev) => ({
        ...prev,
        error: `Failed to load session: ${sessionId}`,
      }));
      return;
    }

    const messages: Message[] = [];
    for (const turn of data.turns) {
      const timestamp = turn.timestamp * 1000;
      messages.push({
        id: crypto.randomUUID(),
        role: "user",
        content: turn.user,
        timestamp,
      });
      const archivedToolArtifacts = unverifiedToolCallArtifacts(turn.assistant, timestamp);
      const assistantContent = archivedToolArtifacts.length > 0
        ? stripToolCallBlocks(turn.assistant) || "[Archived tool call: no verified execution result was recorded.]"
        : turn.assistant;
      messages.push({
        id: crypto.randomUUID(),
        role: "assistant",
        content: assistantContent,
        agentLayer: "picoclaw",
        timestamp,
      });
      if (archivedToolArtifacts.length > 0) {
        messages.push({
          id: crypto.randomUUID(),
          role: "system",
          content: "[Tool Not Verified] Archived TOOL_CALL had no recorded result.",
          timestamp,
          artifacts: archivedToolArtifacts,
        });
      }
      for (const record of turn.tool_calls ?? []) {
        const call: ToolCall = {
          action: String(record.tool ?? "tool"),
          params: record.args && typeof record.args === "object" ? record.args : {},
        };
        const result = decodeStoredToolResult(record.result);
        const error = toolResultError(result);
        const success = !!record.success && !error;
        const artifacts = success
          ? extractArtifacts(call, result).map((artifact) => ({ ...artifact, createdAt: timestamp }))
          : [failedToolArtifact(call, error ?? "Stored tool record is marked as failed.", result)];
        messages.push({
          id: crypto.randomUUID(),
          role: "system",
          content: success
            ? `[Tool: ${call.action}]\n${JSON.stringify(result, null, 2)}`
            : `[Tool: ${call.action}] Error: ${error ?? "Stored tool record is marked as failed."}`,
          timestamp,
          toolCall: call,
          toolResult: JSON.stringify(result),
          artifacts: artifacts.map((artifact) => ({ ...artifact, createdAt: timestamp })),
        });
      }
    }

    lastFailedSessionRef.current = null;
    setState((prev) => ({
      ...prev,
      messages,
      currentSessionId: sessionId,
      error: null,
      ideSuggestion: null,
    }));
  }, []);

  const sendMessage = useCallback(
    async (content: string, role: string, options?: SendMessageOptions) => {
      const isHidden = !!options?.isHidden;
      const toolLoopDepth = options?.toolLoopDepth ?? 0;
      const assistantMode = stateRef.current.assistantMode;
      const incomingAttachments = options?.attachments;

      if (!isHidden && !options?.skipRetrySnapshot) {
        lastVisibleRequestRef.current = { content, role };
      }

      let attachmentSuffix = "";
      if (incomingAttachments?.length) {
        const parts: string[] = [];
        for (const att of incomingAttachments) {
          try {
            const resp = await fetch(att.url);
            if (att.type === "image") {
              const buf = await resp.arrayBuffer();
              const b64 = btoa(String.fromCharCode(...new Uint8Array(buf)));
              parts.push(`[Image: ${att.name}]\ndata:${resp.headers.get("content-type") ?? "image/png"};base64,${b64}`);
            } else {
              const text = await resp.text();
              parts.push(`[Document: ${att.name}]\n${text}`);
            }
          } catch {
            parts.push(`[Attachment: ${att.name} — failed to read]`);
          }
        }
        attachmentSuffix = "\n\n" + parts.join("\n\n");
      }

      const directives = !isHidden
        ? [
            buildWebSearchDirective(stateRef.current.isWebSearchEnabled),
            isCodeRequest(content) ? buildModeDirective(assistantMode) : "",
          ].filter(Boolean)
        : [];

      const outboundContent =
        (directives.length > 0
          ? `${directives.join("\n\n")}\n\nUser request:\n${content}`
          : content) + attachmentSuffix;

      const userMsg: Message = {
        id: crypto.randomUUID(),
        role: "user",
        content,
        timestamp: Date.now(),
        isHidden,
        attachments: incomingAttachments,
      };

      const assistantMsgId = crypto.randomUUID();

      setState((prev) => ({
        ...prev,
        messages: [...prev.messages, userMsg],
        isLoading: true,
        error: null,
        loopStatus: null,
        steering: { readOnly: false, noShell: false },
      }));

      let sessionId = stateRef.current.currentSessionId;

      try {
        if (stateRef.current.isMax) {
          const compatible = await ensureMaxRuntimeCompatibility();
          if (!compatible) {
            throw new Error(
              maxRuntimeRef.current.reason ??
                "MAX indisponível: runtime incompatível com provider externo."
            );
          }
        }

        const initialAssistantMsg: Message = {
          id: assistantMsgId,
          role: "assistant",
          content: "",
            agentRole: role as Message["agentRole"],
            agentLayer: stateRef.current.isMax ? providerForMaxSelection(stateRef.current.externalProvider) : "picoclaw",
          timestamp: Date.now(),
          isStreaming: true,
        };

        setState((prev) => ({
          ...prev,
          messages: [...prev.messages, initialAssistantMsg],
        }));

        let parseBuffer = "";
        let streamClosed = false;
        let lastActivityAt = Date.now();
        let sawResponseChunk = false;
        let sawFailureChunk = false;
        let streamErrorMessage = "";
        let sawNativeBackendEvents = false;
        let maxLoopIterations = 10;
        const nativeToolCalls = new Map<string, ToolCall>();
        const nativeToolArtifactIds = new Map<string, string>();
        const nativeToolKey = (tool: string | undefined, iteration: number | undefined) =>
          `${iteration ?? 0}:${tool ?? "tool"}`;

        const flushBuffer = (buffer: string) => {
          const parsed = parseStreamBuffer(buffer);
          for (const chunk of parsed.chunks) {
            if (chunk.keepalive) continue;
            if (chunk.session_id && !sessionId) {
              sessionId = chunk.session_id;
              setState((prev) => ({
                ...prev,
                currentSessionId: chunk.session_id ?? null,
              }));
            }

            // ── Etapa A/B: handle typed backend events (event-contract.json v1.0) ──
            if (chunk.type === "thinking") {
              sawNativeBackendEvents = true;
              const modelProfile = optionalString(chunk.modelProfile) ?? optionalString(chunk.model_profile);
              const estimatedCostUsd = optionalNumber(chunk.estimatedCostUsd) ?? optionalNumber(chunk.estimated_cost_usd);
              const agentMode = optionalString(chunk.agentMode) ?? optionalString(chunk.agent_mode);
              const swarmPhase = optionalString(chunk.swarmPhase) ?? optionalString(chunk.swarm_phase);
              const swarmAgent = inferSwarmAgent(
                chunk.response,
                optionalString(chunk.swarmAgent) ?? optionalString(chunk.swarm_agent)
              );
              const match = (chunk.response ?? "").match(/Itera(?:ç|c)(?:a|ã)o\s+(\d+)\s+de\s+(\d+)/i);
              const fallbackIteration = chunk.iteration ?? stateRef.current.loopStatus?.iteration ?? 1;
              const fallbackMax = stateRef.current.loopStatus?.maxIterations ?? maxLoopIterations;
              const iteration = match
                ? Number.parseInt(match[1] ?? String(fallbackIteration), 10) || fallbackIteration
                : fallbackIteration;
              const maxIt = match
                ? Number.parseInt(match[2] ?? String(fallbackMax), 10) || fallbackMax
                : fallbackMax;
              maxLoopIterations = maxIt;
              const provider = (chunk.provider as "picoclaw" | "codex" | "openrouter" | "gemini" | "cloud" | undefined)
                ?? (stateRef.current.isMax ? providerForMaxSelection(stateRef.current.externalProvider) : "picoclaw");
              const external = chunk.external ?? (provider === "codex" || provider === "openrouter" || provider === "gemini");
              setState((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        agentModel: optionalString(chunk.model) ?? m.agentModel,
                        modelProfile: modelProfile ?? m.modelProfile,
                        estimatedCostUsd: estimatedCostUsd ?? m.estimatedCostUsd,
                      }
                    : m
                ),
                loopStatus: {
                  iteration,
                  maxIterations: maxIt,
                  currentTool: prev.loopStatus?.currentTool,
                  provider,
                  external,
                  agentMode,
                  swarmPhase,
                  swarmAgent,
                },
              }));
              continue;
            }

            if (chunk.type === "tool_start") {
              sawNativeBackendEvents = true;
              const call: ToolCall = {
                action: String(chunk.tool ?? "tool"),
                params: chunk.args ?? {},
              };
              const key = nativeToolKey(chunk.tool, chunk.iteration);
              const artifactId = `tool:${key}:${crypto.randomUUID()}`;
              nativeToolCalls.set(key, call);
              nativeToolArtifactIds.set(key, artifactId);
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: `[Tool Running: ${chunk.tool}]${chunk.args ? ` ${JSON.stringify(chunk.args)}` : ""}`,
                timestamp: Date.now(),
                toolCall: call,
                artifacts: [pendingToolArtifact(call, artifactId)],
              });
              setState((prev) => ({
                ...prev,
                loopStatus: {
                  iteration: chunk.iteration ?? prev.loopStatus?.iteration ?? 1,
                  maxIterations: prev.loopStatus?.maxIterations ?? maxLoopIterations,
                  currentTool: chunk.tool ?? "",
                  provider: prev.loopStatus?.provider,
                  external: prev.loopStatus?.external,
                },
              }));
              continue;
            }

            if (chunk.type === "tool_result") {
              sawNativeBackendEvents = true;
              const key = nativeToolKey(chunk.tool, chunk.iteration);
              const call = nativeToolCalls.get(key) ?? {
                action: String(chunk.tool ?? "tool"),
                params: {},
              };
              const artifactId = nativeToolArtifactIds.get(key) ?? `tool:${key}:${crypto.randomUUID()}`;
              const resultPayload = chunk.result ?? { output_preview: chunk.output_preview ?? "" };
              const errorText = toolResultError(resultPayload) ?? chunk.output_preview ?? "Tool failed";
              const resultArtifacts = chunk.success
                ? extractArtifacts(call, resultPayload).map((artifact, index) => ({
                    ...artifact,
                    id: index === 0 ? artifactId : `${artifactId}:${index}`,
                    status: "ready" as const,
                  }))
                : [failedToolArtifact(call, errorText, resultPayload, artifactId)];
              onToolResultRef.current?.(call.action, call.params, !!chunk.success, resultPayload);
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: chunk.success
                  ? `[Tool Result: ${chunk.tool}] ${chunk.output_preview ?? ""}`
                  : `[Tool Error: ${chunk.tool}] ${chunk.output_preview ?? ""}`,
                timestamp: Date.now(),
                toolCall: call,
                toolResult: JSON.stringify(resultPayload),
                artifacts: resultArtifacts,
              });
              setState((prev) => ({
                ...prev,
                loopStatus: prev.loopStatus
                  ? { ...prev.loopStatus, currentTool: undefined }
                  : prev.loopStatus,
              }));
              continue;
            }

            if (chunk.type === "tool_blocked") {
              sawNativeBackendEvents = true;
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: `[Tool Blocked: ${chunk.tool}] ${chunk.reason ?? "Blocked by policy"}`,
                timestamp: Date.now(),
              });
              setState((prev) => ({
                ...prev,
                loopStatus: prev.loopStatus
                  ? { ...prev.loopStatus, currentTool: undefined }
                  : prev.loopStatus,
              }));
              continue;
            }

            if (chunk.type === "approval_required" && chunk.tool && chunk.approval_id) {
              sawNativeBackendEvents = true;
              const approvalId = chunk.approval_id;
              const toolName = chunk.tool;
              const toolArgs = chunk.args ?? {};
              const approvalMsgId = crypto.randomUUID();
              const pendingApproval: PendingToolApproval = {
                id: approvalId,
                action: toolName,
                params: toolArgs as Record<string, unknown>,
                reason: `Tool '${toolName}' requires approval`,
                agentRole: normalizeAgentRole(role),
                messageId: approvalMsgId,
                loopDepth: 0,
                requestedAt: Date.now(),
              };
              setState((prev) => ({
                ...prev,
                messages: [
                  ...prev.messages,
                  {
                    id: approvalMsgId,
                    role: "system" as const,
                    content: `[Approval Required: ${toolName}]`,
                    timestamp: Date.now(),
                    toolApproval: { id: approvalId, status: "pending", action: toolName, params: toolArgs as Record<string, unknown> },
                  },
                ],
                pendingApprovals: [...prev.pendingApprovals, pendingApproval],
              }));
              continue;
            }

            if (chunk.type === "routed" && chunk.route) {
              sawNativeBackendEvents = true;
              const routeLabels: Record<string, string> = {
                developer: "Developer",
                "material-scientist": "Material Scientist",
                "project-manager": "Project Manager",
              };
              const routeLabel = routeLabels[chunk.route] ?? chunk.route;
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: `[Matue → ${routeLabel}] ${chunk.reason ?? ""}`.trim(),
                timestamp: Date.now(),
              });
              const suggestIde = shouldSuggestIde(
                chunk.route,
                typeof window !== "undefined" ? window.location.pathname : ""
              );
              setState((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === assistantMsgId ? { ...m, agentRole: normalizeAgentRole(chunk.route!) } : m
                ),
                ideSuggestion: suggestIde
                  ? { reason: chunk.reason ?? "", at: Date.now() }
                  : prev.ideSuggestion,
              }));
              continue;
            }

            if (chunk.type === "escalating") {
              sawNativeBackendEvents = true;
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: `[Escalating Tier ${chunk.from_tier ?? "?"} → ${chunk.to_tier ?? "?"}] ${chunk.reason ?? ""}`,
                timestamp: Date.now(),
              });
              continue;
            }

            if (chunk.type === "final" && typeof chunk.response === "string") {
              sawNativeBackendEvents = true;
              sawResponseChunk = true;
              const modelProfile = optionalString(chunk.modelProfile) ?? optionalString(chunk.model_profile);
              const estimatedCostUsd = optionalNumber(chunk.estimatedCostUsd) ?? optionalNumber(chunk.estimated_cost_usd);
              const providerFromFinal = (chunk.provider as Message["agentLayer"] | undefined)
                ?? (stateRef.current.isMax ? providerForMaxSelection(stateRef.current.externalProvider) : "picoclaw");
              setState((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        content: m.content + chunk.response,
                        agentLayer: providerFromFinal,
                        agentIterations: chunk.iterations ?? m.agentIterations,
                        agentTier: chunk.tier ?? m.agentTier,
                        agentModel: chunk.model ?? m.agentModel,
                        modelProfile: modelProfile ?? m.modelProfile,
                        estimatedCostUsd: estimatedCostUsd ?? m.estimatedCostUsd,
                      }
                    : m
                ),
                loopStatus: null,
              }));
              continue;
            }

            if (chunk.type === "loop_limit_reached") {
              sawNativeBackendEvents = true;
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: `[Loop Limit Reached] Máximo de ${chunk.max ?? maxLoopIterations} iterações.`,
                timestamp: Date.now(),
              });
              setState((prev) => ({ ...prev, loopStatus: null }));
              continue;
            }

            // ── Legacy / backwards-compat response chunks ──
            const responseText = typeof chunk.response === "string" ? chunk.response : "";
            const isFailureChunk = chunk.tier === -1 || !!chunk.error;
            if (isFailureChunk) {
              const providerHint = chunk.provider ? ` (${chunk.provider})` : "";
              const failureText =
                (typeof chunk.error === "string" && chunk.error.trim()) ||
                responseText.trim() ||
                `Provider error${providerHint}`;
              if (failureText) {
                sawFailureChunk = true;
                streamErrorMessage = failureText;
                setState((prev) => ({ ...prev, error: failureText }));
              }
            }
            if (responseText !== "") {
              sawResponseChunk = true;
              const providerLayer = (chunk.provider as Message["agentLayer"] | undefined);
              const modelProfile = optionalString(chunk.modelProfile) ?? optionalString(chunk.model_profile);
              const estimatedCostUsd = optionalNumber(chunk.estimatedCostUsd) ?? optionalNumber(chunk.estimated_cost_usd);
              setState((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        content: m.content + responseText,
                        agentLayer: providerLayer ?? m.agentLayer,
                        agentModel: optionalString(chunk.model) ?? m.agentModel,
                        modelProfile: modelProfile ?? m.modelProfile,
                        estimatedCostUsd: estimatedCostUsd ?? m.estimatedCostUsd,
                      }
                    : m
                ),
              }));
            }
            if (chunk.error) {
              setState((prev) => ({ ...prev, error: chunk.error ?? null }));
            }
          }
          return parsed.remaining;
        };

        const doraJob = createDoraJob(outboundContent, {
          source: "desktop",
          intent: "chat",
          role,
          metadata: {
            sessionId: sessionId ?? "",
            maxMode: stateRef.current.isMax,
            maxProvider: stateRef.current.externalProvider,
            noHistory: Boolean(isHidden),
          },
        });
        const args = buildPicoclawChatArgs(doraJob, { stream: true });

        // Etapa B: use interactive stream to enable stdin writes for approval protocol
        const handlePromise = execToolStreamInteractive(
          { bin: "picoclaw", args },
          (data) => {
            if (streamClosed) return;
            lastActivityAt = Date.now();
            parseBuffer += data + "\n";
            parseBuffer = flushBuffer(parseBuffer);
          },
          (errLine) => {
            if (streamClosed) return;
            lastActivityAt = Date.now();
            console.error("Sidecar stderr:", errLine);
          }
        );
        const handle = await handlePromise;
        streamHandleRef.current = handle;
        const streamPromise = handle.done;

        // WP-40 (mitigations M1 + M3): if the local model is confirmed CPU-only
        // (Ollama install lost GPU acceleration), a 45s watchdog fires before the
        // first token even arrives. Detect it and both widen the watchdog and
        // offer the existing low-resource mode (smaller model) automatically.
        let watchdogMs = stateRef.current.isMax ? STREAM_WATCHDOG_MAX_MS : STREAM_WATCHDOG_LOCAL_MS;
        let cpuFallbackDetected = false;
        if (!stateRef.current.isMax) {
          try {
            const gpuStatus = await checkGpuAcceleration();
            if (gpuStatus.checked && !gpuStatus.accelerated) {
              cpuFallbackDetected = true;
              watchdogMs = STREAM_WATCHDOG_LOCAL_CPU_MS;

              if (!cpuFallbackHandledRef.current) {
                cpuFallbackHandledRef.current = true;
                getLowResourceMode()
                  .then((current) => {
                    if (current.enabled) return;
                    return setLowResourceMode(true).then(() => {
                      setState((prev) => ({
                        ...prev,
                        messages: prev.messages.concat({
                          id: crypto.randomUUID(),
                          role: "system" as const,
                          content:
                            "[Aviso] A IA local esta rodando sem aceleracao de GPU (mais lenta que o normal). " +
                            "Ativei o modo eco automaticamente para usar um modelo menor. " +
                            "Se voce tem uma GPU dedicada, isso pode indicar uma instalacao do Ollama corrompida -- " +
                            "reinstale em ollama.com/download para restaurar a velocidade normal.",
                          timestamp: Date.now(),
                        }),
                      }));
                    });
                  })
                  .catch(() => {});
              }
            }
          } catch {
            // Status unknown -- keep the default watchdog.
          }
        }

        const watchdogPromise = new Promise<ExecResult<string>>((resolve) => {
          const interval = window.setInterval(() => {
            const stalledFor = Date.now() - lastActivityAt;
            if (stalledFor > watchdogMs) {
              window.clearInterval(interval);
              const activeHandle = streamHandleRef.current;
              if (activeHandle) {
                activeHandle.kill().catch(() => {});
              }

              if (!stateRef.current.isMax) {
                // Offer cloud escalation instead of a hard error
                streamClosed = true;
                const escalationMsgId = crypto.randomUUID();
                pendingEscalationRef.current = { content, role, messageId: escalationMsgId };
                setState((prev) => ({
                  ...prev,
                  isLoading: false,
                  messages: prev.messages
                    .filter((m) => m.id !== assistantMsgId)
                    .concat({
                      id: escalationMsgId,
                      role: "system" as const,
                      content: cpuFallbackDetected
                        ? `[Timeout] O modelo local (rodando em CPU, sem aceleracao de GPU) não respondeu em ${Math.floor(watchdogMs / 1000)} s. Deseja escalar para o modelo em nuvem (MAX mode)?`
                        : `[Timeout] O modelo local não respondeu em ${Math.floor(watchdogMs / 1000)} s. Deseja escalar para o modelo em nuvem (MAX mode)?`,
                      timestamp: Date.now(),
                    }),
                }));
                resolve({ success: false, data: null, raw: "", error: WATCHDOG_ESCALATION });
              } else {
                resolve({
                  success: false,
                  data: null,
                  raw: "",
                  error: `Stream watchdog timeout after ${Math.floor(watchdogMs / 1000)}s without data`,
                });
              }
            }
          }, 1000);

          streamPromise.finally(() => {
            streamHandleRef.current = null;
            window.clearInterval(interval);
          });
        });

        const result = await Promise.race([streamPromise, watchdogPromise]);
        streamClosed = true;

        if (parseBuffer.trim()) {
          flushBuffer(parseBuffer + "\n");
        }

        if (!result.success) {
          if (result.error === WATCHDOG_ESCALATION) return; // escalation pending — handled via pendingEscalationRef
          throw new Error(result.error ?? "PicoClaw chat failed");
        }

        const currentMessages = await new Promise<Message[]>((resolve) => {
          setState((prev) => {
            resolve(prev.messages);
            return prev;
          });
        });

        const assistantMsg = currentMessages.find((m) => m.id === assistantMsgId);
        const fullContent = assistantMsg?.content ?? "";
        const hasLegacyToolCalls = TOOL_CALL_BLOCK_TEST.test(fullContent);

        if (sawNativeBackendEvents && !hasLegacyToolCalls) {
          setState((prev) => ({
            ...prev,
            isLoading: false,
            error: sawFailureChunk && !sawResponseChunk ? prev.error : null,
            loopStatus: null,
            messages: prev.messages.map((m) =>
              m.id === assistantMsgId
                ? {
                    ...m,
                    isStreaming: false,
                    content: sanitizeResponse(m.content.trim()) || (streamErrorMessage ? `[Error] ${streamErrorMessage}` : "[No response received]"),
                  }
                : m
            ),
          }));
          listSessions().then((sessions) => {
            setState((prev) => ({ ...prev, sessions }));
          });
          if (sawFailureChunk && !sawResponseChunk) {
            return;
          }
          return;
        }

        const toolCalls: ToolCall[] = [];
        let match: RegExpExecArray | null;
        let hasParseError = false;
        TOOL_CALL_BLOCK_PATTERN.lastIndex = 0;
        while ((match = TOOL_CALL_BLOCK_PATTERN.exec(fullContent)) !== null) {
          bumpMetric("detected");
          const cleaned = match[1].trim().replace(/^```[a-z]*\n?/, "").replace(/\n?```$/, "");
          const oversized = cleaned.length > TOOL_CALL_MAX_BYTES;
          try {
            // Attempt parse even if oversized — a large but valid block is still executed
            toolCalls.push(parseToolCallJSON(cleaned) as unknown as ToolCall);
            bumpMetric("parsed_ok");
          } catch (parseErr: unknown) {
            hasParseError = true;
            bumpMetric("parsed_fail");
            const errMsg = oversized
              ? `TOOL_CALL block too large (${cleaned.length} chars > ${TOOL_CALL_MAX_BYTES} limit). Use file_write to save large content first, then reference the path.`
              : (parseErr instanceof Error ? parseErr.message : String(parseErr));
            console.warn("Failed to parse tool call:", match[1]);
            const failArtifact: Artifact = {
              id: crypto.randomUUID(),
              type: "file",
              title: oversized ? "TOOL_CALL oversized" : "TOOL_CALL parse failure",
              sourceTool: "parser",
              content: `Raw block (first 500 chars):\n${cleaned.slice(0, 500)}\n\nError: ${errMsg}`,
              createdAt: Date.now(),
              status: "failed",
              error: errMsg,
            };
            appendSystemMessage({
              id: crypto.randomUUID(),
              role: "system",
              content: oversized
                ? `[Tool Size Error] TOOL_CALL block (${cleaned.length} chars) exceeds the ${TOOL_CALL_MAX_BYTES}-char limit and was not executed. Ask the model to use file_write for large payloads.`
                : `[Tool Parse Error] A TOOL_CALL block was detected but could not be executed (invalid JSON). The model may need to regenerate.`,
              timestamp: Date.now(),
              artifacts: [failArtifact],
            });
          }
        }

        if (hasParseError && !options?.isParseRetry) {
          setTimeout(() => {
            sendMessage(
              'Your previous response contained a malformed TOOL_CALL block. Please return only a valid TOOL_CALL JSON in the format <<TOOL_CALL>>{"action":"...","params":{...}}<</TOOL_CALL>> with no extra text.',
              role,
              { isHidden: true, isParseRetry: true, skipRetrySnapshot: true }
            );
          }, 200);
        }

        setState((prev) => ({
          ...prev,
          isLoading: false,
          error: sawFailureChunk && !sawResponseChunk ? prev.error : null,
          messages: prev.messages.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  isStreaming: false,
                  content: (() => {
                    const cleaned = sanitizeResponse(
                      m.content
                      .replace(
                        TOOL_CALL_BLOCK_PATTERN,
                        (_full, inner) =>
                          inner.trim().length > TOOL_CALL_MAX_BYTES
                            ? "\n> ⚠ Tool call block exceeded size limit and was removed.\n"
                            : ""
                      )
                      .trim()
                    );
                    if (cleaned) return cleaned;
                    if (streamErrorMessage) return `[Error] ${streamErrorMessage}`;
                    return "[No response received]";
                  })(),
                }
              : m
          ),
        }));

        if (sawFailureChunk && !sawResponseChunk) {
          return;
        }

        const toolResults: string[] = [];
        for (const call of toolCalls) {
          if (assistantMode === "review" && WRITE_TOOL_ACTIONS.has(call.action)) {
            appendSystemMessage({
              id: crypto.randomUUID(),
              role: "system",
              content: `[Tool Blocked: ${call.action}] Review mode is read-only.`,
              timestamp: Date.now(),
              toolCall: call,
              toolApproval: {
                id: crypto.randomUUID(),
                status: "blocked",
                action: call.action,
                params: call.params,
                reason: "Review mode is read-only",
              },
            });
            continue;
          }

          const policy = classifyToolCall(call);

          if (policy.classification === "blocked") {
            appendSystemMessage({
              id: crypto.randomUUID(),
              role: "system",
              content: `[Tool Blocked: ${call.action}] ${policy.reason ?? "Blocked by policy"}`,
              timestamp: Date.now(),
              toolCall: call,
              toolApproval: {
                id: crypto.randomUUID(),
                status: "blocked",
                action: call.action,
                params: call.params,
                reason: policy.reason,
              },
            });
            continue;
          }

          if (policy.classification === "needs_approval") {
            if (call.action === "apply_patch" && assistantMode === "auto") {
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: "[Checkpoint] Auto mode confirmed patch application. Applying now.",
                timestamp: Date.now(),
              });
              const autoApply = await executeToolCall(call, { allowNeedsApproval: true });
              toolResults.push(autoApply.resultText);
              if (autoApply.success) {
                appendSystemMessage({
                  id: crypto.randomUUID(),
                  role: "system",
                  content: "[Checkpoint] Running post-apply test validation.",
                  timestamp: Date.now(),
                });
                const autoTests = await executeToolCall({ action: "run_tests", params: { framework: "auto", timeout: 240 } });
                toolResults.push(autoTests.resultText);
              }
              continue;
            }

            if (call.action === "apply_patch" && assistantMode === "manual") {
              appendSystemMessage({
                id: crypto.randomUUID(),
                role: "system",
                content: "[Manual Mode] Patch proposed but not applied automatically.",
                timestamp: Date.now(),
                toolCall: call,
                toolApproval: {
                  id: crypto.randomUUID(),
                  status: "blocked",
                  action: call.action,
                  params: call.params,
                  reason: "Manual mode requires explicit user application",
                },
              });
              continue;
            }

            const approvalId = crypto.randomUUID();
            const approvalMessageId = crypto.randomUUID();
            const pendingApproval: PendingToolApproval = {
              id: approvalId,
              action: call.action,
              params: call.params,
              reason: policy.reason,
              agentRole: normalizeAgentRole(role),
              loopDepth: toolLoopDepth,
              requestedAt: Date.now(),
              messageId: approvalMessageId,
            };

            setState((prev) => ({
              ...prev,
              pendingApprovals: [...prev.pendingApprovals, pendingApproval],
              messages: [
                ...prev.messages,
                {
                  id: approvalMessageId,
                  role: "system",
                  content: `[Approval Required: ${call.action}] ${policy.reason ?? "Waiting for confirmation"}`,
                  timestamp: Date.now(),
                  toolCall: call,
                  toolApproval: {
                    id: approvalId,
                    status: "pending",
                    action: call.action,
                    params: call.params,
                    reason: policy.reason,
                  },
                },
              ],
            }));
            continue;
          }

          const exec = await executeToolCall(call);
          toolResults.push(exec.resultText);
        }

        listSessions().then((sessions) => {
          setState((prev) => ({ ...prev, sessions }));
        });

        if (toolResults.length > 0) {
          if (toolLoopDepth >= MAX_TOOL_LOOP_DEPTH) {
            appendSystemMessage({
              id: crypto.randomUUID(),
              role: "system",
              content: "[Tool Loop Guard] Automatic tool loop stopped after max depth.",
              timestamp: Date.now(),
            });
          } else {
            setTimeout(() => {
              const autoPrompt = [
                "Tool execution results:",
                ...toolResults,
                "Please evaluate these results and provide only the final user-facing summary.",
              ].join("\n\n");
              sendMessage(autoPrompt, role, {
                isHidden: true,
                toolLoopDepth: toolLoopDepth + 1,
                skipRetrySnapshot: true,
              });
            }, 200);
          }
        }
      } catch (error: any) {
        setState((prev) => ({
          ...prev,
          isLoading: false,
          loopStatus: null,
          error: (() => {
            const raw = error.message || "PicoClaw chat failed";
            const jsonMatch = raw.match(/"(?:error|response)":\s*"([^"]+)"/);
            if (jsonMatch) return jsonMatch[1];
            if (raw.includes("Ollama")) return raw;
            if (raw.includes("stderr:")) {
              const stderr = raw
                .replace(/^.*stderr:\s*/, "")
                .replace(/\s*\|\s*stdout:.*$/, "")
                .trim();
              if (stderr) return stderr;
            }
            return raw;
          })(),
          messages: prev.messages.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  isStreaming: false,
                  content: m.content || "[No response received]",
                }
              : m
          ),
        }));
      }
    },
    [appendSystemMessage, ensureMaxRuntimeCompatibility, executeToolCall]
  );

  const approveToolCall = useCallback(
    async (approvalId: string) => {
      if (streamHandleRef.current) {
        const handle = streamHandleRef.current;
        setState((prev) => ({
          ...prev,
          pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
          messages: prev.messages.map((m) =>
            m.toolApproval?.id === approvalId
              ? { ...m, toolApproval: { ...m.toolApproval, status: "approved" } }
              : m
          ),
        }));
        await handle.write(JSON.stringify({ approved: true, approval_id: approvalId }));
        return;
      }
      const pending = stateRef.current.pendingApprovals.find((p) => p.id === approvalId);
      if (!pending) return;

      const call: ToolCall = {
        action: pending.action,
        params: pending.params,
      };

      setState((prev) => ({
        ...prev,
        pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
        messages: prev.messages.map((m) =>
          m.toolApproval?.id === approvalId
            ? {
                ...m,
                toolApproval: {
                  ...m.toolApproval,
                  status: "approved",
                },
              }
            : m
        ),
      }));

      const exec = await executeToolCall(call, { allowNeedsApproval: true });

      if (exec.success) {
        if (pending.loopDepth >= MAX_TOOL_LOOP_DEPTH) {
          appendSystemMessage({
            id: crypto.randomUUID(),
            role: "system",
            content: "[Tool Loop Guard] Follow-up skipped after max depth.",
            timestamp: Date.now(),
          });
        } else {
          const followUp = `Tool execution results:\n${exec.resultText}\n\nPlease provide only the final user-facing summary.`;
          await sendMessage(followUp, pending.agentRole, {
            isHidden: true,
            toolLoopDepth: pending.loopDepth + 1,
            skipRetrySnapshot: true,
          });
        }
      }
    },
    [appendSystemMessage, executeToolCall, sendMessage]
  );

  const denyToolCall = useCallback((approvalId: string) => {
    if (streamHandleRef.current) {
      const handle = streamHandleRef.current;
      setState((prev) => ({
        ...prev,
        pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
        messages: prev.messages.map((m) =>
          m.toolApproval?.id === approvalId
            ? { ...m, toolApproval: { ...m.toolApproval, status: "denied" }, content: `[Approval Denied] Action was not executed.` }
            : m
        ),
      }));
      void handle.write(JSON.stringify({ approved: false, approval_id: approvalId }));
      return;
    }
    const pending = stateRef.current.pendingApprovals.find((p) => p.id === approvalId);
    if (!pending) return;

    setState((prev) => ({
      ...prev,
      pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
      messages: prev.messages.map((m) =>
        m.toolApproval?.id === approvalId
          ? {
              ...m,
              toolApproval: {
                ...m.toolApproval,
                status: "denied",
              },
              content: `[Approval Denied: ${pending.action}] The action was not executed.`,
            }
          : m
      ),
    }));
  }, []);

  /**
   * Etapa B: approve a backend-driven tool call (approval_required event from picoclaw).
   * Writes the approval decision to the active process stdin.
   */
  const approveBackendTool = useCallback(async (approvalId: string) => {
    const handle = streamHandleRef.current;
    if (!handle) return;
    setState((prev) => ({
      ...prev,
      pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
      messages: prev.messages.map((m) =>
        m.toolApproval?.id === approvalId
          ? { ...m, toolApproval: { ...m.toolApproval, status: "approved" } }
          : m
      ),
    }));
    await handle.write(JSON.stringify({ approved: true, approval_id: approvalId }));
  }, []);

  const denyBackendTool = useCallback(async (approvalId: string) => {
    const handle = streamHandleRef.current;
    setState((prev) => ({
      ...prev,
      pendingApprovals: prev.pendingApprovals.filter((p) => p.id !== approvalId),
      messages: prev.messages.map((m) =>
        m.toolApproval?.id === approvalId
          ? { ...m, toolApproval: { ...m.toolApproval, status: "denied" }, content: `[Approval Denied] Action was not executed.` }
          : m
      ),
    }));
    if (handle) {
      await handle.write(JSON.stringify({ approved: false, approval_id: approvalId }));
    }
  }, []);

  const writeSteering = useCallback(async (action: "stop" | "read_only" | "no_shell" | "use_local" | "use_max") => {
    const handle = streamHandleRef.current;
    if (!handle) return;
    await handle.write(JSON.stringify({ type: "steering", action }));
  }, []);

  const stopAgent = useCallback(async () => {
    await writeSteering("stop");
    const handle = streamHandleRef.current;
    if (handle) {
      await handle.kill();
      streamHandleRef.current = null;
    }
    setState((prev) => ({
      ...prev,
      isLoading: false,
      loopStatus: null,
      messages: prev.messages.map((m) =>
        m.isStreaming ? { ...m, isStreaming: false, content: m.content || "[Stopped]" } : m
      ),
    }));
  }, [writeSteering]);

  const setReadOnly = useCallback(async () => {
    await writeSteering("read_only");
    setState((prev) => ({ ...prev, steering: { ...(prev.steering ?? { readOnly: false, noShell: false }), readOnly: true } }));
  }, [writeSteering]);

  const disableShellForRun = useCallback(async () => {
    await writeSteering("no_shell");
    setState((prev) => ({ ...prev, steering: { ...(prev.steering ?? { readOnly: false, noShell: false }), noShell: true } }));
  }, [writeSteering]);

  const approveEscalation = useCallback(async () => {
    const pending = pendingEscalationRef.current;
    if (!pending) return;
    pendingEscalationRef.current = null;

    // Sync ref before sendMessage so it reads isMax=true immediately
    stateRef.current = { ...stateRef.current, isMax: true };
    setState((prev) => ({
      ...prev,
      isMax: true,
      messages: prev.messages.filter((m) => m.id !== pending.messageId),
    }));
    if (typeof window !== "undefined") localStorage.setItem(MAX_KEY, "true");

    await sendMessage(pending.content, pending.role, { skipRetrySnapshot: true });
  }, [sendMessage]);

  const denyEscalation = useCallback(() => {
    const pending = pendingEscalationRef.current;
    if (!pending) return;
    pendingEscalationRef.current = null;

    setState((prev) => ({
      ...prev,
      messages: prev.messages.map((m) =>
        m.id === pending.messageId
          ? { ...m, content: "[Timeout] Escalada recusada. Tente novamente ou reformule o pedido." }
          : m
      ),
    }));
  }, []);

  const retryLast = useCallback(async () => {
    if (stateRef.current.isLoading) return;

    if (lastFailedSessionRef.current) {
      const sessionId = lastFailedSessionRef.current;
      await loadSession(sessionId);
      return;
    }

    if (lastVisibleRequestRef.current) {
      const { content, role } = lastVisibleRequestRef.current;
      await sendMessage(content, role, { skipRetrySnapshot: true });
    }
  }, [loadSession, sendMessage]);

  const clearError = useCallback(() => {
    setState((prev) => ({ ...prev, error: null }));
  }, []);

  const newChat = useCallback(() => {
    setState((prev) => ({
      ...prev,
      messages: [],
      currentSessionId: null,
      error: null,
      pendingApprovals: [],
      // WP-40: every new conversation starts in matue and drops any stale IDE chip.
      activeRole: INITIAL_ROLE,
      ideSuggestion: null,
    }));
  }, []);

  const clearChat = newChat;

  const dismissIdeSuggestion = useCallback(() => {
    setState((prev) => ({ ...prev, ideSuggestion: null }));
  }, []);

  const setRole = useCallback((role: Message["agentRole"]) => {
    setState((prev) => ({ ...prev, activeRole: role }));
    if (typeof window !== "undefined" && role) {
      localStorage.setItem(ROLE_KEY, role);
    }
  }, []);

  const setMax = useCallback((val: boolean) => {
    if (!val) {
      setState((prev) => ({ ...prev, isMax: false }));
      if (typeof window !== "undefined") {
        localStorage.setItem(MAX_KEY, "false");
      }
      return;
    }

    void ensureMaxRuntimeCompatibility().then((compatible) => {
      if (!compatible) return;
      setState((prev) => ({ ...prev, isMax: true }));
      if (typeof window !== "undefined") {
        localStorage.setItem(MAX_KEY, "true");
      }
    });
  }, [ensureMaxRuntimeCompatibility]);

  const setWebSearchEnabled = useCallback((val: boolean) => {
    setState((prev) => ({ ...prev, isWebSearchEnabled: val }));
    if (typeof window !== "undefined") {
      localStorage.setItem(WEB_SEARCH_KEY, val ? "true" : "false");
    }
  }, []);

  const setExternalProvider = useCallback((provider: ExternalProvider) => {
    setState((prev) => ({ ...prev, externalProvider: provider }));
    if (typeof window !== "undefined") {
      localStorage.setItem(MAX_PROVIDER_KEY, provider);
    }
  }, []);

  const setAssistantMode = useCallback((mode: CodeAssistantMode) => {
    setState((prev) => ({ ...prev, assistantMode: mode }));
    if (typeof window !== "undefined") {
      localStorage.setItem(MODE_KEY, mode);
    }
  }, []);

  return {
    ...state,
    sendMessage,
    stopAgent,
    setReadOnly,
    disableShellForRun,
    setToolResultObserver,
    setRole,
    setMax,
    setWebSearchEnabled,
    setExternalProvider,
    runOpenClawCodexOnboard,
    setAssistantMode,
    clearChat,
    newChat,
    dismissIdeSuggestion,
    loadSessions,
    loadSession,
    approveToolCall,
    denyToolCall,
    approveBackendTool,
    denyBackendTool,
    approveEscalation,
    denyEscalation,
    retryLast,
    clearError,
  };
}
