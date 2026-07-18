"use client";

import { useState } from "react";
import { Search } from "@/components/ui/pixel-icon";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { queryRAG } from "@/lib/cli/minirag";
import type { RAGResult } from "@/lib/types";

export function RAGSearch() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<RAGResult[]>([]);
  const [loading, setLoading] = useState(false);

  const handleSearch = async () => {
    if (!query.trim()) return;
    setLoading(true);
    try {
      const data = await queryRAG(query);
      setResults(data);
    } catch {
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
            placeholder="Search scientific handbooks..."
            className="pl-9"
          />
        </div>
      </div>

      {loading && <p className="text-sm text-muted-foreground">Searching...</p>}

      <div className="space-y-2">
        {results.map((r, i) => (
          <Card key={i} className="transition-none hover:border-primary/30">
            <CardContent className="p-3">
              <div className="flex justify-between items-start mb-1">
                <Badge variant="outline" className="text-xs">{r.source}</Badge>
                <span className="text-xs text-muted-foreground">Score: {(r.score * 100).toFixed(0)}%</span>
              </div>
              <p className="text-sm text-foreground mt-1">{r.chunk}</p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
