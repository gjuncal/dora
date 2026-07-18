"use client";

interface TelemetrySummary {
  total_requests: number;
  success_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  by_tier: Record<string, number>;
  product_readiness?: {
    skill_selection_events: number;
    top_skills: Array<{ id: string; count: number }>;
    draft_skill_count: number;
    baseline: {
      exists: boolean;
      created_at?: string;
      mode?: string;
      passed?: number;
      failed?: number;
      pass_rate?: string;
      safety_passed?: boolean;
    };
    latest_dataset: {
      exists: boolean;
      path: string;
      entries: number;
    };
    fine_tuning_gate: {
      ready: boolean;
      checks: Record<string, boolean>;
    };
  };
}

interface DashboardEmbedProps {
  telemetry: TelemetrySummary | null;
}

function TierBar({ label, value, max }: { label: string; value: number; max: number }) {
  const width = max > 0 ? Math.max(4, Math.round((value / max) * 100)) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-medium text-foreground">{value}</span>
      </div>
      <div className="h-2 rounded-none bg-muted overflow-hidden">
        <div className="h-full bg-primary rounded-none" style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

export function DashboardEmbed({ telemetry }: DashboardEmbedProps) {
  const byTier = telemetry?.by_tier ?? {};
  const tierEntries = Object.entries(byTier).sort(([a], [b]) => Number(a) - Number(b));
  const maxTierCount = tierEntries.reduce((acc, [, count]) => Math.max(acc, count), 0);
  const readiness = telemetry?.product_readiness;
  const gateChecks = readiness?.fine_tuning_gate?.checks ?? {};

  return (
    <div className="rounded-none border border-border bg-card p-5 space-y-5">
      <div>
        <h3 className="text-sm font-semibold text-foreground">Detalhamento de Requests por Tier</h3>
        <p className="text-xs text-muted-foreground mt-1">
          Painel local (sem dependência de dashboard externo em localhost).
        </p>
      </div>

      {tierEntries.length === 0 ? (
        <div className="rounded-none border border-dashed border-border p-6 text-center">
          <p className="text-sm text-muted-foreground">Sem dados de telemetry suficientes ainda.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {tierEntries.map(([tier, count]) => (
            <TierBar key={tier} label={`Tier ${tier}`} value={count} max={maxTierCount} />
          ))}
        </div>
      )}

      {telemetry && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="rounded-none border border-border p-3">
            <p className="text-xs text-muted-foreground">Total Requests</p>
            <p className="text-lg font-semibold">{telemetry.total_requests}</p>
          </div>
          <div className="rounded-none border border-border p-3">
            <p className="text-xs text-muted-foreground">Avg Latency</p>
            <p className="text-lg font-semibold">{telemetry.avg_latency_ms} ms</p>
          </div>
          <div className="rounded-none border border-border p-3">
            <p className="text-xs text-muted-foreground">P95 Latency</p>
            <p className="text-lg font-semibold">{telemetry.p95_latency_ms} ms</p>
          </div>
        </div>
      )}

      {readiness && (
        <div className="space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="rounded-none border border-border p-3">
              <p className="text-xs text-muted-foreground">Skill Selections</p>
              <p className="text-lg font-semibold">{readiness.skill_selection_events}</p>
              <p className="text-xs text-muted-foreground">{readiness.draft_skill_count} draft skills</p>
            </div>
            <div className="rounded-none border border-border p-3">
              <p className="text-xs text-muted-foreground">Eval Baseline</p>
              <p className="text-lg font-semibold">{readiness.baseline.exists ? readiness.baseline.pass_rate || "-" : "Missing"}</p>
              <p className="text-xs text-muted-foreground">
                {readiness.baseline.exists ? `${readiness.baseline.passed ?? 0} passed / ${readiness.baseline.failed ?? 0} failed` : "Run offline baseline"}
              </p>
            </div>
            <div className="rounded-none border border-border p-3">
              <p className="text-xs text-muted-foreground">Fine-Tuning Gate</p>
              <p className="text-lg font-semibold">{readiness.fine_tuning_gate.ready ? "Ready" : "Not ready"}</p>
              <p className="text-xs text-muted-foreground">{readiness.latest_dataset.entries} dataset rows</p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="rounded-none border border-border p-3">
              <p className="text-xs font-medium mb-2">Top Skills</p>
              {readiness.top_skills.length === 0 ? (
                <p className="text-xs text-muted-foreground">No skill selection events yet.</p>
              ) : (
                <div className="space-y-1.5">
                  {readiness.top_skills.map((skill) => (
                    <div key={skill.id} className="flex items-center justify-between text-xs">
                      <span className="truncate text-muted-foreground">{skill.id}</span>
                      <span className="font-medium">{skill.count}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="rounded-none border border-border p-3">
              <p className="text-xs font-medium mb-2">Gate Checks</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                {Object.entries(gateChecks).map(([key, met]) => (
                  <div key={key} className="flex items-center justify-between gap-2 text-xs">
                    <span className="truncate text-muted-foreground">{key.replaceAll("_", " ")}</span>
                    <span className={met ? "text-[hsl(var(--status-online))]" : "text-muted-foreground"}>{met ? "OK" : "Missing"}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
