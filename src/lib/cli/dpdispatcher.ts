import { execTool } from "./executor";
import type { HPCJob } from "@/lib/types";

const BIN = process.env.DPDISPATCHER_BIN || "dpdispatcher";

/** Submit an HPC job from a config JSON file */
export async function submitJob(configPath: string): Promise<{ success: boolean; jobId?: string }> {
  const result = await execTool<any>({
    bin: BIN,
    args: ["submission", "submit", configPath, "--json"],
  });
  return {
    success: result.success,
    jobId: result.data?.job_id,
  };
}

/** List recent jobs (parsed from dpdisp status if available) */
export async function listJobs(): Promise<HPCJob[]> {
  const result = await execTool<any[]>({
    bin: BIN,
    args: ["submission", "status", "--json"],
  });
  if (!result.success || !result.data) return [];
  return result.data.map((j: any) => ({
    id: j.job_id || j.id,
    name: j.name || `Job ${j.job_id}`,
    status: j.status || "queued",
    scheduler: j.batch_type?.toLowerCase() || "slurm",
    submittedAt: j.submitted_at || new Date().toISOString(),
    progress: j.progress,
  }));
}
