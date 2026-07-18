import { execTool } from "./executor";

export interface EmailDraft {
  id: string;
  to: string;
  subject: string;
  body: string;
  thread_ref: string | null;
  status: "draft" | "sent";
  created_at: number;
  sent_at: number | null;
}

/** List email drafts created by the agent (WP-13). Read-only: sending only happens via chat approval. */
export async function listDrafts(status?: "draft" | "sent"): Promise<EmailDraft[]> {
  const args = ["email-drafts-list"];
  if (status) args.push("--status", status);
  const result = await execTool<EmailDraft[]>({ bin: "picoclaw", args, parseJson: true });
  return result.success && result.data ? result.data : [];
}
