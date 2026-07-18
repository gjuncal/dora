"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  approveTaskStep,
  cancelTask,
  createTask,
  denyTaskStep,
  getTaskStatus,
  listTasks,
  planTask,
  resumeTask,
  runTask,
  type CreateTaskOptions,
  type PlanStepInput,
} from "@/lib/cli/dora-tasks";
import type { DoraTask } from "@/lib/dora/tasks";

const POLL_MS = 5000;

export function useAgentTasks() {
  const [tasks, setTasks] = useState<DoraTask[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [selectedTask, setSelectedTask] = useState<DoraTask | null>(null);
  const [events, setEvents] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);
  const selectedTaskIdRef = useRef<string | null>(null);

  useEffect(() => {
    selectedTaskIdRef.current = selectedTaskId;
  }, [selectedTaskId]);

  // Poll the task list on a fixed interval, only while the page is visible. Kept as a plain
  // function local to the effect (rather than a useCallback invoked here) to avoid triggering
  // cascading-render lint warnings for setState calls driven by an effect.
  useEffect(() => {
    async function poll() {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      const list = await listTasks({ limit: 50 });
      setTasks(list);
      setLoading(false);
    }
    poll();
    const timer = setInterval(poll, POLL_MS);
    return () => clearInterval(timer);
  }, []);

  // Load the selected task's detail + events whenever the selection changes.
  useEffect(() => {
    async function loadSelected() {
      if (!selectedTaskId) {
        setSelectedTask(null);
        setEvents([]);
        return;
      }
      const result = await getTaskStatus(selectedTaskId);
      setSelectedTask(result.task);
      setEvents(result.events);
    }
    loadSelected();
  }, [selectedTaskId]);

  const selectTask = useCallback((taskId: string | null) => {
    setSelectedTaskId(taskId);
  }, []);

  // Used by mutating actions below to refresh state immediately after a change -- never called
  // directly from a useEffect body, only from user-triggered event handlers.
  const refreshList = useCallback(async () => {
    const list = await listTasks({ limit: 50 });
    setTasks(list);
  }, []);

  const refreshSelected = useCallback(async () => {
    const id = selectedTaskIdRef.current;
    if (!id) return;
    const result = await getTaskStatus(id);
    setSelectedTask(result.task);
    setEvents(result.events);
  }, []);

  const runAction = useCallback(
    async <T,>(action: () => Promise<T>): Promise<T> => {
      setActionError(null);
      try {
        const result = await action();
        await Promise.all([refreshList(), refreshSelected()]);
        return result;
      } catch (err) {
        setActionError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [refreshList, refreshSelected]
  );

  const create = useCallback(
    (goal: string, options?: CreateTaskOptions) => runAction(() => createTask(goal, options)),
    [runAction]
  );
  const plan = useCallback(
    (taskId: string, steps?: PlanStepInput[]) => runAction(() => planTask(taskId, steps)),
    [runAction]
  );
  const run = useCallback((taskId: string) => runAction(() => runTask(taskId)), [runAction]);
  const resume = useCallback((taskId: string) => runAction(() => resumeTask(taskId)), [runAction]);
  const cancel = useCallback(
    (taskId: string, reason?: string) => runAction(() => cancelTask(taskId, reason)),
    [runAction]
  );
  const approve = useCallback(
    (taskId: string, approvalId: string, reason?: string) => runAction(() => approveTaskStep(taskId, approvalId, reason)),
    [runAction]
  );
  const deny = useCallback(
    (taskId: string, approvalId: string, reason?: string) => runAction(() => denyTaskStep(taskId, approvalId, reason)),
    [runAction]
  );

  return {
    tasks,
    loading,
    selectedTaskId,
    selectedTask,
    events,
    actionError,
    selectTask,
    create,
    plan,
    run,
    resume,
    cancel,
    approve,
    deny,
    refresh: refreshList,
  };
}
