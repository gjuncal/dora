"use client";

import { useState } from "react";
import { BarChart3, FileText, RefreshCw, ShieldCheck, XCircle } from "@/components/ui/pixel-icon";
import { Button } from "@/components/ui/button";
import { type EvalBaselineSummary, runEvalBaseline } from "@/lib/cli/evals";

function formatPercent(value?: number) {
  if (typeof value !== "number") return "-";
  return `${Math.round(value * 100)}%`;
}

export function EvalBaselineCard() {
  const [summary, setSummary] = useState<EvalBaselineSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  async function handleRunBaseline() {
    setRunning(true);
    setError(null);
    const result = await runEvalBaseline();
    if (result.success && result.data) {
      setSummary(result.data);
    } else {
      setError(result.error);
    }
    setRunning(false);
  }

  const passed = summary?.failed === 0 && typeof summary?.total === "number";

  return (
    <div className="rounded-none border border-border bg-card p-5 space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h3 className="text-sm font-semibold text-foreground">Eval Baseline</h3>
          <p className="text-xs text-muted-foreground mt-1">
            Routing, tool selection and safety checks before tuning or release.
          </p>
        </div>
        <Button onClick={handleRunBaseline} disabled={running} size="sm">
          <RefreshCw className={running ? "animate-spin" : ""} />
          {running ? "Running" : "Run baseline"}
        </Button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-none border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          <XCircle className="mt-0.5 size-4" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-none border border-border p-3">
          <p className="text-xs text-muted-foreground">Total Cases</p>
          <p className="text-lg font-semibold">{summary?.total ?? "-"}</p>
        </div>
        <div className="rounded-none border border-border p-3">
          <p className="text-xs text-muted-foreground">Passed</p>
          <p className="text-lg font-semibold">{summary?.passed ?? "-"}</p>
        </div>
        <div className="rounded-none border border-border p-3">
          <p className="text-xs text-muted-foreground">Failed</p>
          <p className="text-lg font-semibold">{summary?.failed ?? "-"}</p>
        </div>
        <div className="rounded-none border border-border p-3">
          <p className="text-xs text-muted-foreground">Pass Rate</p>
          <p className="text-lg font-semibold">{formatPercent(summary?.pass_rate)}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="flex items-center gap-2 rounded-none border border-border p-3 text-sm">
          {passed ? <ShieldCheck className="size-4 text-[hsl(var(--status-online))]" /> : <BarChart3 className="size-4 text-muted-foreground" />}
          <span className="text-muted-foreground">{summary ? (passed ? "Baseline clean" : "Needs review") : "Not run yet"}</span>
        </div>
        <div className="flex items-center gap-2 rounded-none border border-border p-3 text-sm">
          <BarChart3 className="size-4 text-muted-foreground" />
          <span className="truncate text-muted-foreground">{summary?.baseline?.mode ?? "offline"}</span>
        </div>
        <div className="flex items-center gap-2 rounded-none border border-border p-3 text-sm">
          <FileText className="size-4 text-muted-foreground" />
          <span className="truncate text-muted-foreground">{summary?.report?.path ?? "docs/EVAL_BASELINE.md"}</span>
        </div>
      </div>
    </div>
  );
}
