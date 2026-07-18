import { execTool } from "./executor";
import type {
  FeedStatus,
  FeedsRunSummary,
  PatentSearchSummary,
  SavedSearch,
  SourceFilters,
  SourceListResult,
  SourceRecord,
  SourceRunSummary,
  SourceSearchSummary,
  SourceStatusSummary,
} from "@/lib/types";

const BIN = process.env.SOURCECLAW_BIN || "sourceclaw";

function filterArgs(filters?: SourceFilters): string[] {
  if (!filters) return [];
  const args: string[] = [];
  if (filters.status) args.push("--status", filters.status);
  if (filters.type) args.push("--type", filters.type);
  if (filters.doi) args.push("--doi", filters.doi);
  if (filters.search) args.push("--search", filters.search);
  if (filters.limit) args.push("--limit", String(filters.limit));
  if (filters.offset) args.push("--offset", String(filters.offset));
  return args;
}

export async function searchSources(
  query: string,
  connectors?: string[],
  opts?: { rows?: number; contact?: string; fetchOa?: boolean }
): Promise<SourceSearchSummary | { error: string }> {
  const args = ["search", "--query", query];
  if (connectors && connectors.length > 0) args.push("--connectors", connectors.join(","));
  if (opts?.rows) args.push("--rows", String(opts.rows));
  if (opts?.contact) args.push("--contact", opts.contact);
  if (opts?.fetchOa) args.push("--fetch-oa");
  const result = await execTool<SourceSearchSummary>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "search failed" };
  return result.data;
}

export async function runSourceclawOnce(limit?: number): Promise<SourceRunSummary | { error: string }> {
  const args = ["run", "--once"];
  if (limit) args.push("--limit", String(limit));
  const result = await execTool<SourceRunSummary>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "run failed" };
  return result.data;
}

export async function getSourceclawStatus(): Promise<SourceStatusSummary | { error: string }> {
  const result = await execTool<SourceStatusSummary>({ bin: BIN, args: ["status"] });
  if (!result.success || !result.data) return { error: result.error ?? "status failed" };
  return result.data;
}

export async function getSource(id: string): Promise<SourceRecord | { error: string }> {
  const result = await execTool<SourceRecord | { error: string }>({ bin: BIN, args: ["get", "--id", id] });
  if (!result.success || !result.data) return { error: result.error ?? "get failed" };
  return result.data;
}

export async function listSources(filters?: SourceFilters): Promise<SourceListResult> {
  const limit = filters?.limit ?? 50;
  const offset = filters?.offset ?? 0;
  const result = await execTool<SourceListResult>({ bin: BIN, args: ["list", ...filterArgs(filters)] });
  if (result.success && result.data) return result.data;
  return { items: [], total: 0, limit, offset };
}

export async function reviewSource(
  id: string,
  decision: "approved" | "rejected",
  note?: string
): Promise<SourceRecord | { error: string }> {
  const args = ["review", "--id", id, "--decision", decision];
  if (note) args.push("--note", note);
  const result = await execTool<SourceRecord | { error: string }>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "review failed" };
  return result.data;
}

export async function exportSources(
  format: "bib" | "jsonl",
  outputPath: string,
  filters?: Pick<SourceFilters, "status" | "type">,
  ids?: string[]
): Promise<{ written: boolean; path: string; format: string; count: number } | { error: string }> {
  const args = ["export", "--format", format, "--output", outputPath];
  if (filters?.status) args.push("--status", filters.status);
  if (filters?.type) args.push("--type", filters.type);
  if (ids && ids.length > 0) args.push("--ids", ids.join(","));
  const result = await execTool<{ written: boolean; path: string; format: string; count: number }>({
    bin: BIN,
    args,
  });
  if (!result.success || !result.data) return { error: result.error ?? "export failed" };
  return result.data;
}

export async function searchPatents(
  query: string,
  opts?: { connectors?: string[]; rows?: number; cpc?: string; apiKey?: string }
): Promise<PatentSearchSummary | { error: string }> {
  const args = ["patents", "search", "--query", query];
  const connectors = opts?.connectors && opts.connectors.length > 0 ? opts.connectors : ["patentsview"];
  args.push("--connectors", connectors.join(","));
  if (opts?.rows) args.push("--rows", String(opts.rows));
  if (opts?.cpc) args.push("--cpc", opts.cpc);
  if (opts?.apiKey) args.push("--api-key", opts.apiKey);
  const result = await execTool<PatentSearchSummary>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "patent search failed" };
  return result.data;
}

export async function runFeeds(
  opts?: { limit?: number; feed?: string }
): Promise<FeedsRunSummary | { error: string }> {
  const args = ["feeds", "run"];
  if (opts?.limit) args.push("--limit", String(opts.limit));
  if (opts?.feed) args.push("--feed", opts.feed);
  const result = await execTool<FeedsRunSummary>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "feeds run failed" };
  return result.data;
}

export async function listFeedStatus(): Promise<FeedStatus[]> {
  const result = await execTool<{ feeds: FeedStatus[] }>({ bin: BIN, args: ["feeds", "list"] });
  return result.success && result.data ? result.data.feeds : [];
}

export async function listSavedSearches(limit?: number): Promise<SavedSearch[]> {
  const args = ["searches", "list"];
  if (limit) args.push("--limit", String(limit));
  const result = await execTool<SavedSearch[]>({ bin: BIN, args });
  return result.success && result.data ? result.data : [];
}

export async function runSavedSearch(
  id: string,
  opts?: { rows?: number; contact?: string; fetchOa?: boolean }
): Promise<SourceSearchSummary | { error: string }> {
  const args = ["searches", "run", "--id", id];
  if (opts?.rows) args.push("--rows", String(opts.rows));
  if (opts?.contact) args.push("--contact", opts.contact);
  if (opts?.fetchOa) args.push("--fetch-oa");
  const result = await execTool<SourceSearchSummary>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "search run failed" };
  return result.data;
}

export async function setSavedSearchSchedule(
  id: string,
  schedule: string | null
): Promise<SavedSearch | { error: string }> {
  const args = ["searches", "schedule", "--id", id, "--value", schedule ?? ""];
  const result = await execTool<SavedSearch>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "schedule update failed" };
  return result.data;
}
