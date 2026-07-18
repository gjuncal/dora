"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { CreateTaskOptions, PlanStepInput } from "@/lib/cli/dora-tasks";

interface NewTaskDialogProps {
  onCreate: (goal: string, options: CreateTaskOptions) => Promise<{ id: string } | null>;
  onPlan: (taskId: string, steps?: PlanStepInput[]) => Promise<unknown>;
}

export function NewTaskDialog({ onCreate, onPlan }: NewTaskDialogProps) {
  const [open, setOpen] = useState(false);
  const [goal, setGoal] = useState("");
  const [project, setProject] = useState("general");
  const [role, setRole] = useState("developer");
  const [profile, setProfile] = useState("dev");
  const [manualSteps, setManualSteps] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function reset() {
    setGoal("");
    setProject("general");
    setRole("developer");
    setProfile("dev");
    setManualSteps("");
    setError(null);
  }

  async function handleSubmit() {
    if (!goal.trim()) {
      setError("Goal is required.");
      return;
    }

    let steps: PlanStepInput[] | undefined;
    if (manualSteps.trim()) {
      try {
        const parsed = JSON.parse(manualSteps);
        if (!Array.isArray(parsed)) throw new Error("must be a JSON array");
        steps = parsed;
      } catch (err) {
        setError(`Invalid manual steps JSON: ${err instanceof Error ? err.message : String(err)}`);
        return;
      }
    }

    setSubmitting(true);
    setError(null);
    try {
      const task = await onCreate(goal, { project, role, profile });
      if (!task) {
        setError("Failed to create task.");
        return;
      }
      await onPlan(task.id, steps);
      setOpen(false);
      reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" />}>New Task</DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Create a new task</DialogTitle>
          <DialogDescription>
            Describe the goal. Leave manual steps empty to let the LLM planner decompose it, or
            provide a JSON array of steps to skip the planner entirely.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="task-goal">Goal</Label>
            <Textarea
              id="task-goal"
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="Read package.json and write a summary file"
            />
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="task-project">Project</Label>
              <Input id="task-project" value={project} onChange={(e) => setProject(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="task-role">Role</Label>
              <select
                id="task-role"
                className="h-9 w-full rounded-none border border-input bg-background px-2 text-sm"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                <option value="developer">Developer</option>
                <option value="material-scientist">Material Scientist</option>
                <option value="project-manager">Project Manager</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="task-profile">Profile</Label>
              <select
                id="task-profile"
                className="h-9 w-full rounded-none border border-input bg-background px-2 text-sm"
                value={profile}
                onChange={(e) => setProfile(e.target.value)}
              >
                <option value="read_only">read_only</option>
                <option value="research">research</option>
                <option value="dev">dev</option>
                <option value="admin">admin</option>
              </select>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="task-manual-steps">Manual steps (optional, JSON array)</Label>
            <Textarea
              id="task-manual-steps"
              value={manualSteps}
              onChange={(e) => setManualSteps(e.target.value)}
              placeholder='[{"description": "read a.txt", "tool": "file_read", "tool_args": {"path": "a.txt"}}]'
              className="font-mono text-xs"
            />
          </div>

          {error && <p className="text-xs text-destructive">{error}</p>}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={() => setOpen(false)} disabled={submitting}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleSubmit} disabled={submitting}>
            {submitting ? "Creating..." : "Create & Plan"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
