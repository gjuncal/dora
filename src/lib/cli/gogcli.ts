import { execTool } from "./executor";
import type { CalendarEvent, IntegrationStatus } from "@/lib/types";

const BIN = process.env.GOGCLI_BIN || "gogcli";

interface GogcliEnvelope<T> extends IntegrationStatus {
  ok: boolean;
  data: T;
}

export interface GoogleDocItem {
  id: string;
  name: string;
  url: string;
}

function toStatus<T>(result: { success: boolean; data: GogcliEnvelope<T> | null; error: string | null }): IntegrationStatus {
  if (!result.success || !result.data) {
    return {
      configured: false,
      reachable: false,
      error: result.error ?? "Google Workspace command failed",
      message: result.error ?? "Google Workspace command failed",
      source: "google-workspace",
    };
  }
  return {
    configured: !!result.data.configured,
    reachable: !!result.data.reachable,
    message: result.data.message,
    error: result.data.error,
    source: result.data.source,
  };
}

export async function getGogcliStatus(): Promise<IntegrationStatus> {
  const result = await execTool<GogcliEnvelope<{ calendar_id?: string }>>({
    bin: BIN,
    args: ["auth", "status"],
  });
  return toStatus(result);
}

export async function listCalendarEvents(days = 7): Promise<CalendarEvent[]> {
  const result = await execTool<GogcliEnvelope<any[]>>({
    bin: BIN,
    args: ["calendar", "events", "list", "--days", String(days), "--output", "json"],
  });
  if (!result.success || !result.data?.ok || !Array.isArray(result.data.data)) return [];

  return result.data.data.map((e: any) => ({
    id: e.id,
    title: e.summary || e.title || "",
    start: e.start?.dateTime || e.start?.date || "",
    end: e.end?.dateTime || e.end?.date || "",
    location: e.location,
    description: e.description,
  }));
}

export async function listDocs(): Promise<GoogleDocItem[]> {
  const result = await execTool<GogcliEnvelope<any[]>>({
    bin: BIN,
    args: ["drive", "files", "list", "--mime", "application/vnd.google-apps.document", "--output", "json"],
  });
  if (!result.success || !result.data?.ok || !Array.isArray(result.data.data)) return [];
  return result.data.data.map((d: any) => ({ id: d.id, name: d.name, url: d.webViewLink || "" }));
}
