"use client";

import { TaskCard } from "./task-card";
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area";
import type { Task } from "@/lib/types";

interface Column {
  id: string;
  title: string;
  tasks: Task[];
}

interface TaskBoardProps {
  columns: Column[];
}

export function TaskBoard({ columns }: TaskBoardProps) {
  return (
    <ScrollArea className="w-full">
      <div className="flex gap-4 pb-4 min-w-max">
        {columns.map((col) => (
          <div key={col.id} className="w-72 shrink-0">
            {/* Column header */}
            <div className="flex items-center justify-between mb-3 px-1">
              <h3 className="text-sm font-semibold text-foreground">{col.title}</h3>
              <span className="text-xs text-muted-foreground bg-muted rounded-none px-2 py-0.5">
                {col.tasks.length}
              </span>
            </div>

            {/* Cards */}
            <div className="space-y-2">
              {col.tasks.map((task) => (
                <TaskCard key={task.id} task={task} />
              ))}
            </div>
          </div>
        ))}
      </div>
      <ScrollBar orientation="horizontal" />
    </ScrollArea>
  );
}
