"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState } from "@/components/ui/empty-state";
import { Play } from "@/components/ui/pixel-icon";
import { listSavedSearches, runSavedSearch, setSavedSearchSchedule } from "@/lib/cli/sourceclaw";
import type { SavedSearch } from "@/lib/types";

export function SavedSearches({ refreshKey, onRun }: { refreshKey?: number; onRun?: () => void }) {
  const [searches, setSearches] = useState<SavedSearch[]>([]);
  const [loading, setLoading] = useState(false);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [scheduleDrafts, setScheduleDrafts] = useState<Record<string, string>>({});

  const refresh = async () => {
    setLoading(true);
    try {
      const result = await listSavedSearches(20);
      setSearches(result);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, [refreshKey]);

  const handleRun = async (id: string) => {
    setRunningId(id);
    try {
      const result = await runSavedSearch(id);
      if (!("error" in result)) {
        await refresh();
        onRun?.();
      }
    } finally {
      setRunningId(null);
    }
  };

  const handleScheduleSave = async (id: string) => {
    const value = scheduleDrafts[id] ?? "";
    const result = await setSavedSearchSchedule(id, value.trim() || null);
    if (!("error" in result)) await refresh();
  };

  if (!loading && searches.length === 0) {
    return <EmptyState icon="search" title="No saved searches yet" hint="Run a search above to build up history you can re-run later." />;
  }

  return (
    <div className="space-y-2">
      {searches.map((s) => (
        <div key={s.id} className="flex flex-wrap items-center gap-2 border-2 border-border bg-card p-2 text-sm shadow-pixel-sm">
          <div className="min-w-[160px] flex-1">
            <p className="font-medium text-foreground">{s.query}</p>
            <p className="text-xs text-muted-foreground">
              {s.connectors.join(", ")}
              {s.last_run_at ? ` — last run ${new Date(s.last_run_at * 1000).toLocaleString()}` : ""}
            </p>
          </div>
          <Input
            value={scheduleDrafts[s.id] ?? s.schedule ?? ""}
            onChange={(e) => setScheduleDrafts((prev) => ({ ...prev, [s.id]: e.target.value }))}
            onBlur={() => handleScheduleSave(s.id)}
            placeholder="schedule label (e.g. weekly)"
            className="h-8 w-44 text-xs"
          />
          <Button size="xs" variant="outline" disabled={runningId === s.id} onClick={() => handleRun(s.id)}>
            <Play className="h-3.5 w-3.5" /> {runningId === s.id ? "Running..." : "Run again"}
          </Button>
        </div>
      ))}
    </div>
  );
}
