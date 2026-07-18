import { checkBinary, execTool } from "./executor";

interface ToolStatus {
  name: string;
  installed: boolean;
  version?: string;
  status: "online" | "offline" | "warning";
}

interface PicoBuildInfo {
  source_sha256?: string;
  built_at?: string;
  git_hash?: string;
}

interface CachedStatus {
  tools: ToolStatus[];
  picoStatus: { ollama?: string; hint?: string; build?: PicoBuildInfo };
  timestamp: number;
}

const CACHE_TTL_MS = 60000; // 60 seconds
let cache: CachedStatus | null = null;
let cachePromise: Promise<CachedStatus> | null = null;

export async function getHealthStatus(forceRefresh = false): Promise<CachedStatus> {
  const now = Date.now();

  if (!forceRefresh && cache && now - cache.timestamp < CACHE_TTL_MS) {
    return cache;
  }

  // Dedupe in-flight requests
  if (cachePromise) {
    return cachePromise;
  }

  cachePromise = performHealthCheck();
  try {
    cache = await cachePromise;
    return cache;
  } finally {
    cachePromise = null;
  }
}

async function performHealthCheck(): Promise<CachedStatus> {
  const TOOLS = ["picoclaw", "himalaya", "vja", "gogcli", "minirag", "dpdispatcher"];

  const binaryResults = await Promise.all(
    TOOLS.map(async (name) => {
      const r = await checkBinary(name);
      return {
        name,
        installed: r.installed,
        version: r.version,
        status: r.installed ? ("online" as const) : ("offline" as const),
      };
    })
  );

  let picoStatus: { ollama?: string; hint?: string; build?: PicoBuildInfo } = {
    ollama: "offline",
    hint: "picoclaw offline",
  };
  const picoclawInstalled = binaryResults.find((t) => t.name === "picoclaw")?.installed ?? false;

  if (picoclawInstalled) {
    const status = await execTool<{ ollama?: string; hint?: string; build?: PicoBuildInfo }>({
      bin: "picoclaw",
      args: ["status"],
      parseJson: true,
    });

    if (status.success && status.data) {
      picoStatus = status.data;
    }
  }

  return {
    tools: binaryResults,
    picoStatus,
    timestamp: Date.now(),
  };
}

export async function refreshHealthNow(): Promise<CachedStatus> {
  return getHealthStatus(true);
}
