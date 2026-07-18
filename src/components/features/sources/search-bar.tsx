"use client";

import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Search } from "@/components/ui/pixel-icon";
import { searchSources } from "@/lib/cli/sourceclaw";
import type { SourceSearchSummary } from "@/lib/types";

const CONNECTORS = ["crossref", "openalex", "arxiv"] as const;

export function SearchBar({ onSearched }: { onSearched?: () => void }) {
  const [query, setQuery] = useState("");
  const [connectors, setConnectors] = useState<string[]>([...CONNECTORS]);
  const [fetchOa, setFetchOa] = useState(false);
  const [loading, setLoading] = useState(false);
  const [summary, setSummary] = useState<SourceSearchSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggleConnector = (name: string) => {
    setConnectors((prev) => (prev.includes(name) ? prev.filter((c) => c !== name) : [...prev, name]));
  };

  const runSearch = async () => {
    if (!query.trim() || connectors.length === 0) return;
    setLoading(true);
    setError(null);
    try {
      const result = await searchSources(query.trim(), connectors, { fetchOa });
      if ("error" in result) {
        setError(result.error);
        setSummary(null);
      } else {
        setSummary(result);
        onSearched?.();
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runSearch()}
            placeholder="Search academic connectors (e.g. PFAS adsorption MXene)..."
            className="pl-9"
          />
        </div>
        <Button size="sm" onClick={runSearch} disabled={loading || !query.trim() || connectors.length === 0}>
          {loading ? "Searching..." : "Search"}
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
        {CONNECTORS.map((c) => (
          <label key={c} className="flex items-center gap-1.5">
            <input type="checkbox" checked={connectors.includes(c)} onChange={() => toggleConnector(c)} />
            {c}
          </label>
        ))}
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={fetchOa} onChange={(e) => setFetchOa(e.target.checked)} />
          Queue open-access PDFs
        </label>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}

      {summary && (
        <p className="text-xs text-muted-foreground">
          {Object.entries(summary.connectors)
            .map(([name, r]) => (r.error ? `${name}: ${r.error}` : `${name}: ${r.found ?? 0} found`))
            .join(" · ")}
          {" — "}
          {summary.inserted} new, {summary.merged} merged{summary.queued > 0 ? `, ${summary.queued} PDFs queued` : ""}
        </p>
      )}
    </div>
  );
}
