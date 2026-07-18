import { execTool } from "./executor";
import type { Email } from "@/lib/types";

const BIN = process.env.HIMALAYA_BIN || "himalaya";

/** List emails from inbox (default mailbox) */
export async function listEmails(mailbox = "INBOX", count = 20): Promise<Email[]> {
  const result = await execTool<any[]>({
    bin: BIN,
    args: ["envelope", "list", "--folder", mailbox, "--page-size", String(count), "--output", "json"],
  });
  if (!result.success || !result.data) return [];

  return result.data.map((e: any) => ({
    id: String(e.id),
    from: e.from?.addr || e.from?.name || "Unknown",
    subject: e.subject || "(No subject)",
    date: e.date || "",
    preview: e.preview || "",
    isRead: e.flags?.includes("Seen") ?? false,
    hasAttachments: e.has_attachment || false,
  }));
}

/** Read a single email body */
export async function readEmail(id: string, mailbox = "INBOX"): Promise<string> {
  const result = await execTool<string>({
    bin: BIN,
    args: ["message", "read", id, "--folder", mailbox, "--output", "plain"],
    parseJson: false,
  });
  return result.raw;
}

/** Send an email */
export async function sendEmail(to: string, subject: string, body: string): Promise<boolean> {
  // himalaya uses stdin for body — we use a workaround with --body flag if available
  const result = await execTool({
    bin: BIN,
    args: ["message", "send", "--to", to, "--subject", subject, "--body", body],
    parseJson: false,
  });
  return result.success;
}
