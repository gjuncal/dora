import { execTool } from "@/lib/cli/executor";

export type ExportFormat = "json" | "markdown" | "csv";

export async function exportSession(
  sessionId: string,
  format: ExportFormat,
  outputPath?: string
): Promise<{ path: string } | { error: string }> {
  const args = [
    "export",
    "--session-id",
    sessionId,
    "--format",
    format,
  ];
  if (outputPath) args.push("--output", outputPath);

  const result = await execTool<{ exported: boolean; path: string; format: string }>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });

  if (!result.success || !result.data) {
    return { error: result.error ?? "Export failed" };
  }
  return { path: result.data.path };
}
