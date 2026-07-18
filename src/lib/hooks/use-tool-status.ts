"use client";

import { useState, useEffect } from "react";
import { getHealthStatus, refreshHealthNow } from "@/lib/cli/health-cache";
import { computeBuildFreshness, type BuildFreshness } from "@/lib/build-freshness";

export interface ToolStatus {
  name: string;
  installed: boolean;
  version?: string;
  status: "online" | "offline" | "warning";
}

export function useToolStatus() {
  const [tools, setTools] = useState<ToolStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [offlineMode, setOfflineMode] = useState(false);
  const [offlineReason, setOfflineReason] = useState<string | null>(null);
  const [buildFreshness, setBuildFreshness] = useState<BuildFreshness>("unknown");

  useEffect(() => {
    async function check() {
      const status = await getHealthStatus();

      setTools(status.tools);
      setBuildFreshness(
        computeBuildFreshness(status.picoStatus.build?.source_sha256, process.env.NEXT_PUBLIC_SOURCE_SHA256)
      );

      const picoclawInstalled = status.tools.find((t) => t.name === "picoclaw")?.installed ?? false;
      if (!picoclawInstalled) {
        setOfflineMode(true);
        setOfflineReason("picoclaw sidecar unavailable");
        setLoading(false);
        return;
      }

      if ((status.picoStatus.ollama ?? "offline") !== "online") {
        setOfflineMode(true);
        setOfflineReason(status.picoStatus.hint ?? "ollama offline");
      } else {
        setOfflineMode(false);
        setOfflineReason(null);
      }

      setLoading(false);
    }

    check();
  }, []);

  return { tools, loading, offlineMode, offlineReason, buildFreshness, refresh: refreshHealthNow };
}
