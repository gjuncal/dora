import { execTool } from "./executor";

export interface LowResourceStatus {
  enabled: boolean;
  model?: string;
}

export async function getLowResourceMode(): Promise<LowResourceStatus> {
  const result = await execTool<LowResourceStatus>({
    bin: "picoclaw",
    args: ["low-resource-mode", "status"],
    parseJson: true,
  });
  return result.data ?? { enabled: false };
}

/** Broadcast so any mounted status indicator (status bar) refreshes immediately. */
export const LOW_RESOURCE_EVENT = "toneclaw:low-resource-changed";

export async function setLowResourceMode(enabled: boolean): Promise<LowResourceStatus> {
  const result = await execTool<LowResourceStatus>({
    bin: "picoclaw",
    args: ["low-resource-mode", enabled ? "on" : "off"],
    parseJson: true,
  });
  const status = result.data ?? { enabled };
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(LOW_RESOURCE_EVENT, { detail: status }));
  }
  return status;
}

/** Read current state and flip it, emitting {@link LOW_RESOURCE_EVENT}. Used by the `/eco` command. */
export async function toggleLowResourceMode(): Promise<LowResourceStatus> {
  const current = await getLowResourceMode();
  return setLowResourceMode(!current.enabled);
}
