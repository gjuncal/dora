"use client";

import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RefreshCw } from "@/components/ui/pixel-icon";
import { getSourceclawStatus, runSourceclawOnce } from "@/lib/cli/sourceclaw";
import type { SourceStatusSummary } from "@/lib/types";

const PIPELINE_ORDER = [
  "discovered", "queued", "fetched", "extracted", "deduped", "scored", "in_review",
];

export function PipelineStatus({ onRun }: { onRun?: () => void }) {
  const [status, setStatus] = useState<SourceStatusSummary | null>(null);
  const [running, setRunning] = useState(false);

  const refresh = async () => {
    const result = await getSourceclawStatus();
    if (!("error" in result)) setStatus(result);
  };

  useEffect(() => {
    refresh();
  }, []);

  const handleRun = async () => {
    setRunning(true);
    try {
      await runSourceclawOnce();
      await refresh();
      onRun?.();
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      {PIPELINE_ORDER.map((s) => (
        <Badge key={s} variant="outline" className="text-xs">
          {s}: {status?.sources_by_status?.[s] ?? 0}
        </Badge>
      ))}
      {status && (status.sources_by_status?.approved ?? 0) > 0 && (
        <Badge className="text-xs">approved: {status.sources_by_status.approved}</Badge>
      )}
      <Button size="sm" variant="outline" onClick={handleRun} disabled={running}>
        <RefreshCw className="h-3.5 w-3.5" /> {running ? "Running..." : "Run pipeline"}
      </Button>
    </div>
  );
}
