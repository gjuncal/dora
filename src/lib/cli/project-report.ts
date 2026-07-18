import { execTool } from "./executor";

export interface ProjectReport {
  reportMarkdown: string;
  projectId: string | null;
  openTaskCount: number;
  doneTaskCount: number;
  sessionCount: number;
  vikunjaConfigured: boolean;
}

interface RawProjectReport {
  report_markdown: string;
  project_id: string | null;
  open_task_count: number;
  done_task_count: number;
  session_count: number;
  vikunja_configured: boolean;
}

/** WP-14: MD status report aggregating real Vikunja tasks/projects + recent session activity. */
export async function generateProjectReport(projectId?: string): Promise<ProjectReport | null> {
  const args = ["project-report"];
  if (projectId) args.push("--project", projectId);

  const result = await execTool<RawProjectReport>({ bin: "picoclaw", args, parseJson: true });
  if (!result.success || !result.data) return null;

  return {
    reportMarkdown: result.data.report_markdown,
    projectId: result.data.project_id,
    openTaskCount: result.data.open_task_count,
    doneTaskCount: result.data.done_task_count,
    sessionCount: result.data.session_count,
    vikunjaConfigured: result.data.vikunja_configured,
  };
}
