"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Check, Folder, Globe, X } from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";
import type { SourceRecord } from "@/lib/types";

function authorsOf(source: SourceRecord): string {
  try {
    const authors = JSON.parse(source.authors_json ?? "[]") as string[];
    if (authors.length === 0) return "Unknown authors";
    if (authors.length > 3) return `${authors.slice(0, 3).join("; ")} et al.`;
    return authors.join("; ");
  } catch {
    return "Unknown authors";
  }
}

async function openExternal(target: string) {
  const { open } = await import("@tauri-apps/plugin-shell");
  await open(target);
}

interface SourceCardProps {
  source: SourceRecord;
  selected?: boolean;
  busy?: boolean;
  onSelect?: (id: string) => void;
  onApprove?: (id: string) => void;
  onReject?: (id: string) => void;
}

export function SourceCard({ source, selected, busy, onSelect, onApprove, onReject }: SourceCardProps) {
  const canReview = source.status === "in_review" || source.status === "rejected";

  return (
    <Card
      onClick={() => onSelect?.(source.id)}
      className={cn(
        "cursor-pointer transition-none hover:border-primary/40",
        selected && "border-primary shadow-[6px_6px_0_hsl(var(--primary)/0.35)]"
      )}
    >
      <CardHeader className="pb-2">
        <div className="flex items-start justify-between gap-3">
          <CardTitle className="text-sm leading-snug">{source.title ?? "(no title)"}</CardTitle>
          <div className="flex shrink-0 gap-1">
            <Badge variant="outline" className="text-xs">{source.type}</Badge>
            <Badge variant="secondary" className="text-xs">{source.status}</Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-2 text-xs text-muted-foreground">
        <p>{authorsOf(source)}{source.venue ? ` — ${source.venue}` : ""}{source.year ? ` (${source.year})` : ""}</p>

        <div className="flex flex-wrap items-center gap-2">
          {source.doi && (
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); openExternal(`https://doi.org/${source.doi}`); }}
              className="inline-flex items-center gap-1 text-primary hover:underline"
            >
              <Globe className="h-3 w-3" /> {source.doi}
            </button>
          )}
          {typeof source.trust_score === "number" && (
            <Badge variant="outline" className="text-xs">trust {(source.trust_score * 100).toFixed(0)}%</Badge>
          )}
          {typeof source.relevance_score === "number" && (
            <Badge variant="outline" className="text-xs">relevance {(source.relevance_score * 100).toFixed(0)}%</Badge>
          )}
        </div>

        {source.abstract && (
          <p className="line-clamp-3 text-foreground/80">{source.abstract}</p>
        )}

        {source.review_note && (
          <p className="italic text-destructive/80">note: {source.review_note}</p>
        )}

        <div className="flex flex-wrap gap-2 pt-1" onClick={(e) => e.stopPropagation()}>
          {canReview && (
            <>
              <Button size="xs" disabled={busy} onClick={() => onApprove?.(source.id)}>
                <Check className="h-3.5 w-3.5" /> Approve
              </Button>
              <Button size="xs" variant="destructive" disabled={busy} onClick={() => onReject?.(source.id)}>
                <X className="h-3.5 w-3.5" /> Reject
              </Button>
            </>
          )}
          {source.raw_path && (
            <Button
              size="xs"
              variant="outline"
              onClick={() => openExternal(source.raw_path as string)}
            >
              <Folder className="h-3.5 w-3.5" /> Open PDF
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
