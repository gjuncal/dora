"use client";

import { useAgentTasks } from "@/lib/hooks/use-agent-tasks";
import { TaskList } from "@/components/features/agent/task-list";
import { TaskDetail } from "@/components/features/agent/task-detail";
import { NewTaskDialog } from "@/components/features/agent/new-task-dialog";

export default function AgentPage() {
  const {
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
    cancel,
    approve,
    deny,
  } = useAgentTasks();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Agent Tasks</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Supervise Hermes/Claw tasks (WP-05) without opening the chat: plan, run, approve, and
            track steps end to end.
          </p>
        </div>
        <NewTaskDialog onCreate={create} onPlan={plan} />
      </div>

      {actionError && <p className="text-sm text-destructive">{actionError}</p>}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,320px)_1fr]">
        <TaskList tasks={tasks} selectedTaskId={selectedTaskId} onSelect={selectTask} loading={loading} />

        {selectedTask ? (
          <TaskDetail
            task={selectedTask}
            events={events}
            onPlan={(taskId) => plan(taskId)}
            onRun={(taskId) => run(taskId)}
            onCancel={(taskId, reason) => cancel(taskId, reason)}
            onApprove={(taskId, approvalId) => approve(taskId, approvalId)}
            onDeny={(taskId, approvalId, reason) => deny(taskId, approvalId, reason)}
          />
        ) : (
          <p className="text-sm text-muted-foreground">Select a task to see its plan, steps, and timeline.</p>
        )}
      </div>
    </div>
  );
}
