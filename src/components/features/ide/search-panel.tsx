"use client";

import { forwardRef, useState } from "react";
import { Loader2, Search } from "@/components/ui/pixel-icon";
import { repoSearch } from "@/lib/cli/ide-tools";
import { groupSearchMatches, type SearchMatch } from "@/lib/ide/search-results";

interface SearchPanelProps {
  onOpenAtLine: (path: string, line: number) => void;
}

export const SearchPanel = forwardRef<HTMLInputElement, SearchPanelProps>(function SearchPanel(
  { onOpenAtLine },
  ref
) {
  const [pattern, setPattern] = useState("");
  const [matches, setMatches] = useState<SearchMatch[]>([]);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const search = async () => {
    if (!pattern.trim()) return;
    setSearching(true);
    setError(null);
    const outcome = await repoSearch(pattern.trim());
    setSearching(false);
    if ("error" in outcome) {
      setError(outcome.error);
      setMatches([]);
      return;
    }
    setMatches(outcome.matches);
  };

  const grouped = groupSearchMatches(matches);

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 p-2">
      <div className="flex shrink-0 items-center gap-2">
        <div className="flex flex-1 items-center gap-1.5 border-2 border-border bg-background px-2">
          <Search className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <input
            ref={ref}
            value={pattern}
            onChange={(e) => setPattern(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void search();
            }}
            placeholder="buscar no projeto (regex)"
            className="h-8 flex-1 bg-transparent text-xs outline-none"
          />
        </div>
        {searching && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-muted-foreground" />}
      </div>
      {error && <p className="shrink-0 text-xs text-destructive">{error}</p>}
      <div className="min-h-0 flex-1 overflow-auto">
        {grouped.length === 0 ? (
          <p className="p-1 text-xs text-muted-foreground">Sem resultados.</p>
        ) : (
          grouped.map((group) => (
            <div key={group.file} className="mb-2">
              <div className="border-b border-border/70 px-1 py-0.5 text-xs font-bold text-foreground">
                {group.file} ({group.matches.length})
              </div>
              {group.matches.map((match, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => onOpenAtLine(group.file, match.line)}
                  className="block w-full truncate px-2 py-0.5 text-left font-mono text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <span className="text-primary">{match.line}:</span> {match.text}
                </button>
              ))}
            </div>
          ))
        )}
      </div>
    </div>
  );
});
