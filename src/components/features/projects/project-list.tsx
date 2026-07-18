"use client";

import { cn } from "@/lib/utils";
import type { Project } from "@/lib/types";

interface ProjectListProps {
  projects: Project[];
  activeId: number | null;
  onSelect: (id: number) => void;
}

export function ProjectList({ projects, activeId, onSelect }: ProjectListProps) {
  return (
    <div className="space-y-1">
      {projects.map((p) => (
        <button
          key={p.id}
          onClick={() => onSelect(p.id)}
          className={cn(
            "w-full text-left px-3 py-2 rounded-none text-sm transition-none",
            activeId === p.id
              ? "bg-primary/10 text-primary font-medium"
              : "text-muted-foreground hover:text-foreground hover:bg-muted"
          )}
        >
          {p.title}
        </button>
      ))}
    </div>
  );
}
