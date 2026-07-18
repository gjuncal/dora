import { execTool } from "@/lib/cli/executor";

export interface BackupManifest {
  id: string;
  created_at: number;
  backup_dir: string;
  file_count: number;
  total_size_bytes: number;
}

export async function createBackup(): Promise<BackupManifest | { error: string }> {
  const result = await execTool<BackupManifest & { error?: string }>({
    bin: "picoclaw",
    args: ["backup", "create"],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "backup create failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}

export async function listBackups(): Promise<BackupManifest[]> {
  const result = await execTool<{ backups?: BackupManifest[] }>({
    bin: "picoclaw",
    args: ["backup", "list"],
    parseJson: true,
  });
  return result.success && result.data?.backups ? result.data.backups : [];
}

export async function verifyBackup(
  backupDir: string
): Promise<{ ok: boolean; mismatches: string[]; missing: string[] } | { error: string }> {
  const result = await execTool<{ ok: boolean; mismatches: string[]; missing: string[]; error?: string }>({
    bin: "picoclaw",
    args: ["backup", "verify", "--dir", backupDir],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "backup verify failed" };
  if (result.data.error) return { error: result.data.error };
  return result.data;
}
