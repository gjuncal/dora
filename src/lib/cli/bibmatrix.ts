import { execTool } from "./executor";
import type { BibEntry, BibEntryFilters, BibEntryInput } from "@/lib/types";

const BIN = process.env.BIBMATRIX_BIN || "bibmatrix";

function toBase64Json(data: unknown): string {
  return btoa(unescape(encodeURIComponent(JSON.stringify(data))));
}

function filterArgs(filters?: BibEntryFilters): string[] {
  if (!filters) return [];
  const args: string[] = [];
  if (filters.material) args.push("--material", filters.material);
  if (filters.pfas) args.push("--pfas", filters.pfas);
  if (filters.metodo) args.push("--metodo", filters.metodo);
  if (filters.type) args.push("--type", filters.type);
  if (filters.status) args.push("--status", filters.status);
  if (filters.search) args.push("--search", filters.search);
  return args;
}

export async function listBibEntries(filters?: BibEntryFilters): Promise<BibEntry[]> {
  const result = await execTool<BibEntry[]>({
    bin: BIN,
    args: ["list", ...filterArgs(filters)],
  });
  return result.success && result.data ? result.data : [];
}

export async function getBibEntry(id: string): Promise<BibEntry | { error: string }> {
  const result = await execTool<BibEntry | { error: string }>({
    bin: BIN,
    args: ["get", "--id", id],
  });
  if (!result.success || !result.data) return { error: result.error ?? "get failed" };
  return result.data;
}

export async function addBibEntry(data: BibEntryInput, auto = false): Promise<BibEntry | { error: string }> {
  const args = ["add", "--data-b64", toBase64Json(data)];
  if (auto) args.push("--auto");
  const result = await execTool<BibEntry | { error: string }>({ bin: BIN, args });
  if (!result.success || !result.data) return { error: result.error ?? "add failed" };
  return result.data;
}

export async function updateBibEntry(id: string, data: BibEntryInput): Promise<BibEntry | { error: string }> {
  const result = await execTool<BibEntry | { error: string }>({
    bin: BIN,
    args: ["update", "--id", id, "--data-b64", toBase64Json(data)],
  });
  if (!result.success || !result.data) return { error: result.error ?? "update failed" };
  return result.data;
}

export async function deleteBibEntry(id: string): Promise<{ deleted: string } | { error: string }> {
  const result = await execTool<{ deleted: string } | { error: string }>({
    bin: BIN,
    args: ["delete", "--id", id],
  });
  if (!result.success || !result.data) return { error: result.error ?? "delete failed" };
  return result.data;
}

export async function markBibEntryRead(id: string): Promise<BibEntry | { error: string; missing?: string[] }> {
  const result = await execTool<BibEntry | { error: string; missing?: string[] }>({
    bin: BIN,
    args: ["mark-read", "--id", id],
  });
  if (!result.success || !result.data) return { error: result.error ?? "mark-read failed" };
  return result.data;
}

export async function validateDoi(doi: string): Promise<boolean> {
  const result = await execTool<{ doi: string; valid: boolean }>({
    bin: BIN,
    args: ["validate-doi", "--doi", doi],
  });
  return !!(result.success && result.data && result.data.valid);
}

export async function crossrefLookup(doi: string): Promise<Partial<BibEntry> | { error: string }> {
  const result = await execTool<Partial<BibEntry> | { error: string }>({
    bin: BIN,
    args: ["crossref-lookup", "--doi", doi],
  });
  if (!result.success || !result.data) return { error: result.error ?? "crossref-lookup failed" };
  return result.data;
}

export async function exportBibMatrix(
  format: "bib" | "csv",
  outputPath: string,
  filters?: BibEntryFilters,
  ids?: string[]
): Promise<{ written: boolean; path: string; format: string; count: number } | { error: string }> {
  const args = ["export", "--format", format, "--output", outputPath, ...filterArgs(filters)];
  if (ids && ids.length > 0) args.push("--ids", ids.join(","));
  const result = await execTool<{ written: boolean; path: string; format: string; count: number }>({
    bin: BIN,
    args,
  });
  if (!result.success || !result.data) return { error: result.error ?? "export failed" };
  return result.data;
}
