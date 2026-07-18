"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Loader2 } from "@/components/ui/pixel-icon";
import { runTests, type RunTestsResult } from "@/lib/cli/ide-tools";
import { classifyTestOutput } from "@/lib/ide/test-output";
import { cn } from "@/lib/utils";

interface TestsPanelProps {
  result: RunTestsResult | null;
  onResult: (result: RunTestsResult | null) => void;
}

export function TestsPanel({ result, onResult }: TestsPanelProps) {
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setRunning(true);
    setError(null);
    const outcome = await runTests();
    setRunning(false);
    if ("error" in outcome) {
      setError(outcome.error);
      return;
    }
    onResult(outcome);
  };

  const output = result?.runs.map((r) => `$ ${r.command}\n${r.stdout}${r.stderr}`).join("\n\n") ?? "";
  const lines = classifyTestOutput(output);

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 p-2">
      <div className="flex shrink-0 items-center gap-2">
        <Button size="sm" onClick={run} disabled={running}>
          {running && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {running ? "rodando..." : "rodar testes"}
        </Button>
        {result && (
          <span className={cn("text-xs font-bold", result.success ? "text-status-online" : "text-status-error")}>
            {result.summary}
          </span>
        )}
      </div>
      {error && <p className="shrink-0 text-xs text-destructive">{error}</p>}
      <div className="min-h-0 flex-1 overflow-auto border-2 border-border bg-background p-2 font-mono text-xs">
        {lines.length === 0 || (lines.length === 1 && lines[0].text === "") ? (
          <p className="text-muted-foreground">Nenhum teste rodado ainda.</p>
        ) : (
          lines.map((line, i) => (
            <div
              key={i}
              className={cn(
                "whitespace-pre-wrap",
                line.kind === "fail" && "text-status-error",
                line.kind === "pass" && "text-status-online"
              )}
            >
              {line.text}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
