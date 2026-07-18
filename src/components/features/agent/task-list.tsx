"use client";

import { cn } from "@/lib/utils";
import { TaskStatusBadge } from "./task-status-badge";
import { EmptyState } from "@/components/ui/empty-state";
import type { DoraTask } from "@/lib/dora/tasks";

interface TaskListProps {
  tasks: DoraTask[];
  selectedTaskId: string | null;
  onSelect: (taskId: string) => void;
  loading: boolean;
}

export function TaskList({ tasks, selectedTaskId, onSelect, loading }: TaskListProps) {
  if (loading && tasks.length === 0) {
    return <p className="text-sm text-muted-foreground">Carregando tarefas...</p>;
  }

  if (tasks.length === 0) {
    return <EmptyState icon="bulletlist" title="nenhuma tarefa ainda" hint="Crie uma para comecar." />;
  }

  return (
    <div className="space-y-2">
      {tasks.map((task) => (
        <button
          key={task.id}
          onClick={() => onSelect(task.id)}
          className={cn(
            "w-full rounded-none border px-3 py-2.5 text-left transition-none",
            selectedTaskId === task.id ? "border-primary bg-primary/5" : "border-border/60 bg-card/60 hover:bg-muted"
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <p className="truncate text-sm font-medium text-foreground">{task.goal}</p>
            <TaskStatusBadge status={task.status} />
          </div>
          <div className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
            <span>{task.project}</span>
            <span>&middot;</span>
            <span>
              {task.steps.filter((s) => s.status === "completed").length}/{task.steps.length} steps
            </span>
          </div>
        </button>
      ))}
    </div>
  );
}
