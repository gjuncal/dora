"use client";

import { useState, useEffect } from "react";
import { getVjaStatus, listProjects, listTasks } from "@/lib/cli/vja";
import { TaskBoard } from "@/components/features/projects/task-board";
import { ProjectList } from "@/components/features/projects/project-list";
import { ProjectReportDialog } from "@/components/features/projects/project-report-dialog";
import type { IntegrationStatus, Task, Project } from "@/lib/types";

export default function ProjectsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<number | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const loadProjects = async () => {
      setIsLoading(true);
      const [vjaStatus, ps] = await Promise.all([getVjaStatus(), listProjects()]);
      if (cancelled) return;
      setStatus(vjaStatus);
      setProjects(ps);
      if (ps.length > 0) {
        setActiveProject((current) => current ?? ps[0].id);
      } else {
        setActiveProject(null);
        setTasks([]);
      }
      setIsLoading(false);
    };

    void loadProjects();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (activeProject === null) return;
    let cancelled = false;
    void listTasks(activeProject).then((nextTasks) => {
      if (!cancelled) setTasks(nextTasks);
    }).catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [activeProject]);

  const columns = [
    { id: "todo",   title: "To Do",       tasks: tasks.filter(t => !t.done && t.priority < 3) },
    { id: "active", title: "In Progress", tasks: tasks.filter(t => !t.done && t.priority >= 3) },
    { id: "done",   title: "Done",        tasks: tasks.filter(t => t.done) },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Projects</h1>
          <p className="text-sm text-muted-foreground mt-1">Vikunja task management</p>
        </div>
        <ProjectReportDialog projectId={activeProject} />
      </div>

      {isLoading ? (
        <div className="rounded-none border border-border/60 bg-card/60 p-4 text-sm text-muted-foreground">
          Loading Vikunja projects...
        </div>
      ) : status && !status.configured ? (
        <div className="rounded-none border border-[hsl(var(--status-warning))]/30 bg-[hsl(var(--status-warning))]/10 p-4 text-sm text-[hsl(var(--status-warning))]">
          {status.message || "Vikunja is not configured."}
        </div>
      ) : status && !status.reachable ? (
        <div className="rounded-none border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">
          {status.error || status.message || "dora could not reach Vikunja."}
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-none border border-border/60 bg-card/60 p-4 text-sm text-muted-foreground">
          Vikunja is reachable, but no projects were returned.
        </div>
      ) : (
      <div className="flex gap-6">
        <div className="w-48 shrink-0">
          <h3 className="text-xs font-semibold text-muted-foreground uppercase mb-2">Projects</h3>
          <ProjectList projects={projects} activeId={activeProject} onSelect={setActiveProject} />
        </div>
        <div className="flex-1 min-w-0">
          <TaskBoard columns={columns} />
        </div>
      </div>
      )}
    </div>
  );
}
