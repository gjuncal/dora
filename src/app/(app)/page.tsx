"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MetricCard } from "@/components/features/analytics/metric-card";
import { DoraNodePanel } from "@/components/features/system/dora-node-panel";
import { execTool } from "@/lib/cli/executor";
import { getSessionsStats } from "@/lib/cli/sessions";
import { useToolStatus } from "@/lib/hooks/use-tool-status";
import { useDoraRuntimeStatus } from "@/lib/hooks/use-dora-runtime-status";
import { Zap, MessageSquare, CheckCircle, Atom, ListTodo, Cpu, Mail } from "@/components/ui/pixel-icon";

interface OllamaStatus {
  ollama: "online" | "offline";
  model: string;
  hint?: string;
}

export default function DashboardPage() {
  const router = useRouter();
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);
  const [msgCount, setMsgCount] = useState(0);
  const { tools, offlineMode } = useToolStatus();
  const doraRuntime = useDoraRuntimeStatus({ tools, offlineMode });

  useEffect(() => {
    (async () => {
      try {
        const stats = await getSessionsStats();
        if (stats) {
          setMsgCount(stats.total_sessions);
        }
      } catch {
        setMsgCount(0);
      }

      try {
        const r = await execTool<OllamaStatus>({ bin: "picoclaw", args: ["status"] });
        if (r.success && r.data) setOllamaStatus(r.data);
      } catch {
        // Continue even if Ollama check fails
      }
    })();
  }, []);

  const ollamaOnline = ollamaStatus?.ollama === "online";

  return (
    <div className="space-y-8">
      <div>
        <h1 className="pixel-glow text-5xl font-bold lowercase leading-none text-foreground">dashboard</h1>
        <p className="mt-2 text-2xl lowercase leading-none text-primary">dora local system overview</p>
      </div>

      {/* Metric cards row */}
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard title="Messages" value={msgCount} subtitle="Chat history" icon={MessageSquare} />
        <MetricCard title="Active Tasks" value={0} subtitle="From Vikunja" icon={ListTodo} />
        <MetricCard
          title="HPC Jobs"
          value={(doraRuntime.status?.jobCounts.queued ?? 0) + (doraRuntime.status?.jobCounts.running ?? 0)}
          subtitle="Queued & running"
          icon={Cpu}
        />
        <MetricCard title="Emails" value={0} subtitle="Unread count" icon={Mail} />
      </div>

      {/* Quick actions */}
      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <Card
          className="cursor-pointer transition-none hover:border-primary"
          onClick={() => router.push("/chat")}
        >
          <CardContent className="flex min-h-24 items-center gap-6 p-5">
            <div className="pixel-panel flex h-16 w-16 items-center justify-center border-2 border-primary bg-primary/10">
              <MessageSquare className="h-10 w-10 text-primary stroke-[2.5]" />
            </div>
            <div>
              <p className="text-3xl font-bold lowercase leading-none text-foreground">start a chat</p>
              <p className="mt-2 text-xl lowercase leading-none text-primary">Talk to your AI assistant</p>
            </div>
          </CardContent>
        </Card>

        <Card
          className="cursor-pointer transition-none hover:border-primary"
          onClick={() => router.push("/materials")}
        >
          <CardContent className="flex min-h-24 items-center gap-6 p-5">
            <div className="pixel-panel flex h-16 w-16 items-center justify-center border-2 border-primary bg-primary/10">
              <Atom className="h-10 w-10 text-primary stroke-[2.5]" />
            </div>
            <div>
              <p className="text-3xl font-bold lowercase leading-none text-foreground">run simulation</p>
              <p className="mt-2 text-xl lowercase leading-none text-primary">Submit HPC job</p>
            </div>
          </CardContent>
        </Card>

        <Card
          className="cursor-pointer transition-none hover:border-primary"
          onClick={() => router.push("/projects")}
        >
          <CardContent className="flex min-h-24 items-center gap-6 p-5">
            <div className="pixel-panel flex h-16 w-16 items-center justify-center border-2 border-[hsl(var(--status-warning))] bg-[hsl(var(--status-warning))]/10">
              <CheckCircle className="h-10 w-10 text-[hsl(var(--status-warning))] stroke-[2.5]" />
            </div>
            <div>
              <p className="text-3xl font-bold lowercase leading-none text-foreground">review tasks</p>
              <p className="mt-2 text-xl lowercase leading-none text-primary">Open project board</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <DoraNodePanel
        nodes={doraRuntime.nodes}
        runtimeStatus={doraRuntime.status}
        loading={doraRuntime.loading}
        error={doraRuntime.error}
      />

      {/* System status */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-3 text-3xl lowercase">
            <Zap className="h-7 w-7 text-primary fill-primary" />
            system status
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-2xl lowercase text-primary">
          {ollamaStatus === null ? (
            <p>Checking Ollama...</p>
          ) : ollamaOnline ? (
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-none bg-[hsl(var(--status-online))]" />
              <span>
                Ollama online - model: <code className="font-mono text-xl">{ollamaStatus.model}</code>
              </span>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-none bg-[hsl(var(--status-offline))]" />
                <span>Ollama offline</span>
              </div>
              <code className="block rounded-none border border-border bg-muted px-3 py-2 font-mono text-xl">
                ollama serve
              </code>
              <p className="text-xl">
                Then pull a model:{" "}
                <code className="font-mono">ollama pull qwen2.5-coder:7b</code>
              </p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

