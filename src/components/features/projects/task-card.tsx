import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { Task } from "@/lib/types";

const PRIORITY_MAP: Record<number, { label: string; className: string }> = {
  0: { label: "",       className: "" },
  1: { label: "Low",    className: "bg-muted text-muted-foreground" },
  2: { label: "Medium", className: "bg-role-pm/10 text-role-pm" },
  3: { label: "High",   className: "bg-[hsl(var(--status-warning))]/15 text-[hsl(var(--status-warning))]" },
  4: { label: "Urgent", className: "bg-destructive/10 text-destructive" },
};

export function TaskCard({ task }: { task: Task }) {
  const prio = PRIORITY_MAP[task.priority] || PRIORITY_MAP[0];

  return (
    <Card className="transition-none hover:shadow-pixel hover:border-primary/20 cursor-pointer">
      <CardContent className="p-3 space-y-2">
        <p className={cn("text-sm font-medium", task.done && "line-through text-muted-foreground")}>
          {task.title}
        </p>

        <div className="flex items-center gap-1.5 flex-wrap">
          {prio.label && (
            <Badge variant="outline" className={cn("text-xs h-4 px-1.5", prio.className)}>
              {prio.label}
            </Badge>
          )}
          {task.labels.map((l) => (
            <Badge key={l} variant="secondary" className="text-xs h-4 px-1.5">{l}</Badge>
          ))}
        </div>

        {task.dueDate && (
          <p className="text-xs text-muted-foreground">
            Due: {new Date(task.dueDate).toLocaleDateString()}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
