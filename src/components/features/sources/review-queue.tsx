"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ChevronLeft, ChevronRight, Search } from "@/components/ui/pixel-icon";
import { SourceCard } from "./source-card";
import { listSources, reviewSource } from "@/lib/cli/sourceclaw";
import type { SourceFilters, SourceRecord, SourceStatus, SourceType } from "@/lib/types";

const STATUSES: SourceStatus[] = [
  "discovered", "queued", "fetched", "extracted", "deduped", "scored",
  "in_review", "approved", "rejected", "superseded", "failed",
];
const TYPES: SourceType[] = ["article", "preprint", "patent", "news", "report", "standard", "official_doc", "dataset"];

const PAGE_SIZE = 20;

function selectClassName() {
  return "h-9 w-full min-w-0 rounded-none border border-input bg-transparent px-2.5 py-1 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";
}

function isTypingTarget(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

export function ReviewQueue({ refreshKey }: { refreshKey?: number }) {
  const [status, setStatus] = useState<SourceStatus | "">("in_review");
  const [type, setType] = useState<SourceType | "">("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);

  const [items, setItems] = useState<SourceRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const filters: SourceFilters = { limit: PAGE_SIZE, offset };
      if (status) filters.status = status;
      if (type) filters.type = type;
      if (search) filters.search = search;
      const result = await listSources(filters);
      setItems(result.items);
      setTotal(result.total);
      setSelectedId((prev) => {
        if (prev && result.items.some((s) => s.id === prev)) return prev;
        return result.items[0]?.id ?? null;
      });
    } finally {
      setLoading(false);
    }
  }, [status, type, search, offset]);

  useEffect(() => {
    refresh();
  }, [refresh, refreshKey]);

  useEffect(() => {
    setOffset(0);
  }, [status, type, search]);

  const applyDecision = useCallback(
    async (id: string, decision: "approved" | "rejected") => {
      setBusyId(id);
      try {
        const result = await reviewSource(id, decision);
        if (!("error" in result)) {
          setItems((prev) => prev.filter((s) => s.id !== id));
          setTotal((prev) => Math.max(0, prev - 1));
        }
      } finally {
        setBusyId(null);
      }
    },
    []
  );

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (isTypingTarget(e.target)) return;
      if (items.length === 0) return;
      const idx = items.findIndex((s) => s.id === selectedId);

      if (e.key === "ArrowDown" || e.key === "j") {
        e.preventDefault();
        const next = items[Math.min(items.length - 1, idx + 1)];
        if (next) setSelectedId(next.id);
      } else if (e.key === "ArrowUp" || e.key === "k") {
        e.preventDefault();
        const prev = items[Math.max(0, idx - 1)];
        if (prev) setSelectedId(prev.id);
      } else if ((e.key === "a" || e.key === "A") && selectedId) {
        e.preventDefault();
        applyDecision(selectedId, "approved");
      } else if ((e.key === "r" || e.key === "R") && selectedId) {
        e.preventDefault();
        applyDecision(selectedId, "rejected");
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [items, selectedId, applyDecision]);

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);

  return (
    <div ref={containerRef} className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search title/abstract..."
            className="pl-9"
          />
        </div>
        <select
          className={selectClassName() + " w-40"}
          value={status}
          onChange={(e) => setStatus(e.target.value as SourceStatus | "")}
        >
          <option value="">Any status</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <select
          className={selectClassName() + " w-36"}
          value={type}
          onChange={(e) => setType(e.target.value as SourceType | "")}
        >
          <option value="">Any type</option>
          {TYPES.map((t) => (
            <option key={t} value={t}>{t}</option>
          ))}
        </select>
      </div>

      <p className="text-xs text-muted-foreground">
        {total > 0 ? `${pageStart}-${pageEnd} of ${total}` : "0 results"} — shortcuts: j/k navigate, a approve, r reject
      </p>

      {loading && <p className="text-sm text-muted-foreground">Loading...</p>}

      {!loading && items.length === 0 ? (
        <EmptyState icon="file-text" title="No sources here" hint="Adjust filters or run a search to discover more." />
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {items.map((source) => (
            <SourceCard
              key={source.id}
              source={source}
              selected={source.id === selectedId}
              busy={busyId === source.id}
              onSelect={setSelectedId}
              onApprove={(id) => applyDecision(id, "approved")}
              onReject={(id) => applyDecision(id, "rejected")}
            />
          ))}
        </div>
      )}

      {total > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
          >
            <ChevronLeft className="h-4 w-4" /> Prev
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset((o) => o + PAGE_SIZE)}
          >
            Next <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      )}
    </div>
  );
}
