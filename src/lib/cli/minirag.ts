import { execTool } from "./executor";
import type { RAGResult } from "@/lib/types";

const BIN = process.env.MINIRAG_BIN || "minirag";

export async function queryRAG(query: string, topK = 5): Promise<RAGResult[]> {
  const result = await execTool<any[]>({
    bin: BIN,
    args: ["query", "--text", query, "--top-k", String(topK), "--output", "json"],
  });
  if (!result.success || !result.data) return [];

  return result.data.map((r: any) => ({
    chunk: r.text || r.chunk || "",
    source: r.source || r.file || "unknown",
    score: r.score || 0,
  }));
}
