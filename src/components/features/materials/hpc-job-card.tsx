import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { HPCJob } from "@/lib/types";

const STATUS_MAP = {
  queued:    { color: "bg-[hsl(var(--status-warning))]/10 text-[hsl(var(--status-warning))] border-[hsl(var(--status-warning))]/20", label: "Queued" },
  running:   { color: "bg-role-scientist/10 text-role-scientist border-role-scientist/20", label: "Running" },
  completed: { color: "bg-[hsl(var(--status-online))]/10 text-[hsl(var(--status-online))] border-[hsl(var(--status-online))]/20", label: "Completed" },
  failed:    { color: "bg-destructive/10 text-destructive border-destructive/20", label: "Failed" },
  canceled:  { color: "bg-muted text-muted-foreground border-border", label: "Canceled" },
};

export function HPCJobCard({ job }: { job: HPCJob }) {
  const st = STATUS_MAP[job.status];
  return (
    <Card className="transition-none hover:shadow-pixel">
      <CardHeader className="pb-2">
        <div className="flex justify-between items-start">
          <CardTitle className="text-sm font-medium">{job.name}</CardTitle>
          <Badge variant="outline" className={cn("text-xs", st.color)}>{st.label}</Badge>
        </div>
      </CardHeader>
      <CardContent className="text-xs text-muted-foreground space-y-1">
        <p>ID: <code className="font-mono text-foreground">{job.id}</code></p>
        <p>Scheduler: {job.scheduler.toUpperCase()}</p>
        <p>Submitted: {new Date(job.submittedAt).toLocaleString()}</p>
        {job.status === "running" && job.progress !== undefined && (
          <div className="mt-2">
            <div className="h-1.5 rounded-none bg-muted overflow-hidden">
              <div
                className="h-full rounded-none bg-primary transition-none"
                style={{ width: `${job.progress}%` }}
              />
            </div>
            <span className="text-xs mt-0.5">{job.progress}%</span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
