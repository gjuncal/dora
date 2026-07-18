"use client";

import { useEffect, useState } from "react";
import { MetricCard } from "@/components/features/analytics/metric-card";
import { DashboardEmbed } from "@/components/features/analytics/dashboard-embed";
import { EvalBaselineCard } from "@/components/features/analytics/eval-baseline-card";
import { execTool } from "@/lib/cli/executor";

interface HistoryEntry {
  role: string;
  user: string;
  assistant: string;
  tool_calls?: Array<{ tool: string }>;
}

interface TelemetrySummary {
  total_requests: number;
  success_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  by_tier: Record<string, number>;
}

export default function AnalyticsPage() {
  const [totalChats, setTotalChats] = useState(0);
  const [toolsInvoked, setToolsInvoked] = useState(0);
  const [telemetry, setTelemetry] = useState<TelemetrySummary | null>(null);

  useEffect(() => {
    // Count turns and tool invocations from picoclaw history (all roles combined)
    const roles = ["matue", "developer", "material-scientist", "project-manager"];
    Promise.all(
      roles.map((role) =>
        execTool<HistoryEntry[]>({
          bin: "picoclaw",
          args: ["history", "list", "--role", role, "--limit", "1000"],
        }).then((r) => (Array.isArray(r.data) ? r.data : [])).catch(() => [] as HistoryEntry[])
      )
    ).then((entriesByRole) => {
      const allEntries = entriesByRole.flat();
      setTotalChats(allEntries.length);
      setToolsInvoked(
        allEntries.reduce((sum, entry) => sum + (entry.tool_calls?.length ?? 0), 0)
      );
    });

    execTool<TelemetrySummary>({
      bin: "picoclaw",
      args: ["telemetry", "summary", "--limit", "5000"],
    }).then((r) => {
      if (r.success && r.data) setTelemetry(r.data);
    }).catch(() => {});

  }, []);

  const successRate = telemetry ? `${telemetry.success_rate}%` : "-";
  const avgLatency = telemetry ? `${telemetry.avg_latency_ms} ms` : "-";
  const totalRequests = telemetry?.total_requests ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">Analytics</h1>
        <p className="text-sm text-muted-foreground mt-1">Agent usage &amp; cost overview</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Total Chats" value={totalChats} subtitle="Turns across all roles" />
        <MetricCard title="Tools Invoked" value={toolsInvoked} subtitle="Tool calls across roles" />
        <MetricCard title="Requests" value={totalRequests} subtitle="Telemetry records" />
        <MetricCard title="Success Rate" value={successRate} subtitle={`Avg latency: ${avgLatency}`} />
      </div>

      <DashboardEmbed telemetry={telemetry} />

      <EvalBaselineCard />
    </div>
  );
}

