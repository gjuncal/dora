import fs from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/cli/executor", () => ({
  execTool: vi.fn(),
  execToolStream: vi.fn(),
  execToolStreamInteractive: vi.fn(),
}));
vi.mock("@/lib/cli/sessions", () => ({
  listSessions: vi.fn(async () => []),
  getSession: vi.fn(async () => null),
}));
vi.mock("@/lib/agent/tool-registry", () => ({
  dispatchTool: vi.fn(async () => ({ action: "noop", params: {}, result: {} })),
}));
vi.mock("@/lib/agent/memory", () => ({
  recordToolExecution: vi.fn(async () => ({})),
}));

import { buildModeDirective, parseStreamBuffer, sanitizeResponse, parseToolCallJSON } from "@/lib/hooks/use-chat";

describe("use-chat core helpers", () => {
  it("parses streamed sidecar lines and preserves trailing buffer", () => {
    const fixturePath = path.join(process.cwd(), "tests", "fixtures", "picoclaw-stream.ndjson");
    const stream = fs.readFileSync(fixturePath, "utf8");

    // Emulate an incomplete final JSON line split across chunks.
    const partial = `${stream}\n{"response":"incomplete"`;
    const parsed = parseStreamBuffer(partial);

    expect(parsed.chunks.length).toBe(5);
    expect(parsed.chunks[0].session_id).toBe("sess_test123");
    expect(parsed.chunks[1].response).toBe("Hello");
    expect(parsed.chunks[2].response).toBe(" world");
    expect(parsed.chunks[3].error).toBe("transient warning");
    expect(parsed.remaining).toBe('{"response":"incomplete"');
  });

  it("parses optional model profile and cost fields", () => {
    const parsed = parseStreamBuffer(
      '{"type":"final","response":"ok","tier":4,"model":"gemini-2.5","model_profile":"cheap_agent","estimated_cost_usd":0.002}\n'
    );

    expect(parsed.chunks).toHaveLength(1);
    expect(parsed.chunks[0].model).toBe("gemini-2.5");
    expect(parsed.chunks[0].model_profile).toBe("cheap_agent");
    expect(parsed.chunks[0].estimated_cost_usd).toBe(0.002);
  });

  it("parses optional swarm status fields", () => {
    const parsed = parseStreamBuffer(
      '{"type":"thinking","response":"Swarm-lite: planner iniciando...","tier":3,"agent_mode":"swarm-lite","swarm_phase":"planning","swarm_agent":"planner"}\n'
    );

    expect(parsed.chunks).toHaveLength(1);
    expect(parsed.chunks[0].agent_mode).toBe("swarm-lite");
    expect(parsed.chunks[0].swarm_phase).toBe("planning");
    expect(parsed.chunks[0].swarm_agent).toBe("planner");
  });

  it("sanitizes fake attachment and fake UI guidance", () => {
    const raw = [
      "Segue em anexo a planilha para download.",
      "[download do arquivo](https://example.com/fake.xlsx)",
      "Clique no botao de baixar para salvar.",
      "",
      "Resultado real: calculo concluido.",
    ].join("\n");

    const cleaned = sanitizeResponse(raw);

    expect(cleaned).toContain("Resultado real: calculo concluido.");
    expect(cleaned.toLowerCase()).not.toContain("anexo");
    expect(cleaned.toLowerCase()).not.toContain("download");
    expect(cleaned.toLowerCase()).not.toContain("botao");
  });

  it("builds mode directives for manual, auto and review", () => {
    const manual = buildModeDirective("manual");
    const auto = buildModeDirective("auto");
    const review = buildModeDirective("review");

    expect(manual).toContain("plan -> propose unified diff");
    expect(auto).toContain("apply_patch");
    expect(review).toContain("Findings by severity");
  });
});

// ── QA Scenario 3: parse error (invalid JSON) ────────────────────────────────
describe("parseToolCallJSON — scenario 3: parse error", () => {
  it("parses valid strict JSON on first attempt", () => {
    const result = parseToolCallJSON('{"action":"excel_create","params":{"path":"test.xlsx","rows":[]}}');
    expect((result as any).action).toBe("excel_create");
  });

  it("normalises smart double-quotes on second attempt", () => {
    // U+201C / U+201D — LLMs occasionally emit these
    const raw = "\u201caction\u201d: \u201cshell\u201d, \u201cparams\u201d: {\"command\": \"ls\"}";
    const result = parseToolCallJSON(`{${raw}}`);
    expect((result as any).action).toBe("shell");
  });

  it("removes trailing comma on second attempt", () => {
    const result = parseToolCallJSON('{"action":"shell","params":{"command":"ls",}}');
    expect((result as any).action).toBe("shell");
  });

  it("throws after both attempts when JSON is truly invalid", () => {
    // Unquoted key — not fixable by light normalisation
    expect(() => parseToolCallJSON('{"action": "shell", "params": {command: "ls"}}')).toThrow();
  });
});

// ── QA Scenario 4: oversized block ──────────────────────────────────────────
describe("parseToolCallJSON — scenario 4: oversized but valid JSON", () => {
  it("still parses a syntactically valid block even when it exceeds 8 KB", () => {
    // parseToolCallJSON itself has no size limit — size rejection happens in the hook loop.
    // This test confirms large but valid JSON is not corrupted by the normaliser.
    const bigCommand = "x".repeat(9000);
    const raw = JSON.stringify({ action: "shell", params: { command: bigCommand } });
    expect(raw.length).toBeGreaterThan(8192);
    const result = parseToolCallJSON(raw);
    expect((result as any).action).toBe("shell");
    expect(((result as any).params as any).command).toBe(bigCommand);
  });
});
