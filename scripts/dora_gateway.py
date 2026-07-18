from __future__ import annotations

import argparse
import json
import sys
import time

from dora_core.contracts import DoraJob, DoraNode
from dora_core.gateway import DoraGateway, GatewayConfig
from dora_core.orchestrator import (
    PlanningError,
    approve_task_step,
    cancel_task,
    create_task,
    plan_task,
    resume_task,
    run_task,
)

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dora-gateway")
    subparsers = parser.add_subparsers(dest="command")

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("--db", default="")

    jobs_parser = subparsers.add_parser("jobs")
    jobs_parser.add_argument("--status", default="")
    jobs_parser.add_argument("--limit", type=int, default=50)
    jobs_parser.add_argument("--db", default="")

    job_parser = subparsers.add_parser("job")
    job_parser.add_argument("job_id")
    job_parser.add_argument("--db", default="")

    events_parser = subparsers.add_parser("events")
    events_parser.add_argument("job_id")
    events_parser.add_argument("--limit", type=int, default=100)
    events_parser.add_argument("--db", default="")

    enqueue_parser = subparsers.add_parser("enqueue")
    enqueue_parser.add_argument("--input", required=True)
    enqueue_parser.add_argument("--source", default="telegram")
    enqueue_parser.add_argument("--intent", default="chat")
    enqueue_parser.add_argument("--capability", action="append", default=[])
    enqueue_parser.add_argument("--db", default="")

    poll_parser = subparsers.add_parser("poll-once")
    poll_parser.add_argument("--offset", type=int)
    poll_parser.add_argument("--timeout", type=int, default=25)
    poll_parser.add_argument("--db", default="")

    work_parser = subparsers.add_parser("work-once")
    work_parser.add_argument("--db", default="")

    loop_parser = subparsers.add_parser("loop")
    loop_parser.add_argument("--db", default="")
    loop_parser.add_argument("--poll-telegram", action="store_true")
    loop_parser.add_argument("--interval", type=float, default=5.0)
    loop_parser.add_argument("--cycles", type=int, default=0, help="0 runs forever")
    loop_parser.add_argument("--offset", type=int)

    approve_parser = subparsers.add_parser("approve")
    approve_parser.add_argument("approval_id")
    approve_parser.add_argument("--reason", default="approved remotely")
    approve_parser.add_argument("--db", default="")

    deny_parser = subparsers.add_parser("deny")
    deny_parser.add_argument("approval_id")
    deny_parser.add_argument("--reason", default="denied remotely")
    deny_parser.add_argument("--db", default="")

    cancel_parser = subparsers.add_parser("cancel")
    cancel_parser.add_argument("job_id")
    cancel_parser.add_argument("--reason", default="canceled remotely")
    cancel_parser.add_argument("--db", default="")

    retry_parser = subparsers.add_parser("retry")
    retry_parser.add_argument("job_id")
    retry_parser.add_argument("--db", default="")

    node_parser = subparsers.add_parser("register-node")
    node_parser.add_argument("--node-id", required=True)
    node_parser.add_argument("--role", required=True, choices=["local", "gateway", "worker", "cloud"])
    node_parser.add_argument("--status", default="online", choices=["online", "offline", "busy", "unknown"])
    node_parser.add_argument("--label", default="")
    node_parser.add_argument("--capability", action="append", default=[])
    node_parser.add_argument("--metadata", action="append", default=[])
    node_parser.add_argument("--worker-url", default="")
    node_parser.add_argument("--db", default="")

    unregister_node_parser = subparsers.add_parser("unregister-node")
    unregister_node_parser.add_argument("node_id")
    unregister_node_parser.add_argument("--db", default="")

    # WP-05: tasks (goal -> ordered steps, checkpointed for resume)
    task_parser = subparsers.add_parser("task")
    task_subparsers = task_parser.add_subparsers(dest="task_command")

    task_create_parser = task_subparsers.add_parser("create")
    task_create_parser.add_argument("--goal", required=True)
    task_create_parser.add_argument("--project", default="general")
    task_create_parser.add_argument("--role", default="developer")
    task_create_parser.add_argument("--profile", default="dev")
    task_create_parser.add_argument("--db", default="")

    task_plan_parser = task_subparsers.add_parser("plan")
    task_plan_parser.add_argument("task_id")
    task_plan_parser.add_argument("--steps-json", default="", help="manual plan: JSON array of {description,tool,tool_args}")
    task_plan_parser.add_argument("--steps-file", default="", help="manual plan: path to a JSON file (avoids shell quoting)")
    task_plan_parser.add_argument("--db", default="")

    task_run_parser = task_subparsers.add_parser("run")
    task_run_parser.add_argument("task_id")
    task_run_parser.add_argument("--db", default="")

    task_resume_parser = task_subparsers.add_parser("resume")
    task_resume_parser.add_argument("task_id")
    task_resume_parser.add_argument("--db", default="")

    task_status_parser = task_subparsers.add_parser("status")
    task_status_parser.add_argument("task_id")
    task_status_parser.add_argument("--db", default="")

    task_list_parser = task_subparsers.add_parser("list")
    task_list_parser.add_argument("--status", default="")
    task_list_parser.add_argument("--project", default="")
    task_list_parser.add_argument("--limit", type=int, default=50)
    task_list_parser.add_argument("--db", default="")

    task_cancel_parser = task_subparsers.add_parser("cancel")
    task_cancel_parser.add_argument("task_id")
    task_cancel_parser.add_argument("--reason", default="")
    task_cancel_parser.add_argument("--db", default="")

    task_approve_parser = task_subparsers.add_parser("approve")
    task_approve_parser.add_argument("task_id")
    task_approve_parser.add_argument("approval_id")
    task_approve_parser.add_argument("--reason", default="approved")
    task_approve_parser.add_argument("--db", default="")

    task_deny_parser = task_subparsers.add_parser("deny")
    task_deny_parser.add_argument("task_id")
    task_deny_parser.add_argument("approval_id")
    task_deny_parser.add_argument("--reason", default="denied")
    task_deny_parser.add_argument("--db", default="")

    args = parser.parse_args(argv)
    config = GatewayConfig.from_env()
    if getattr(args, "db", ""):
        config.store_path = args.db

    if args.command == "status":
        try:
            gateway = DoraGateway(config)
            print(json.dumps(gateway.runtime_status(), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps({"ok": False, "db": config.store_path, "telegram_configured": bool(config.telegram_token), "error": str(exc)}))
            return 1
        return 0

    gateway = DoraGateway(config)

    if args.command == "enqueue":
        job = DoraJob(
            input=args.input,
            source=args.source,
            intent=args.intent,
            required_capabilities=list(args.capability or []),
        )
        print(json.dumps(gateway.enqueue_job(job), ensure_ascii=False))
        return 0

    if args.command == "jobs":
        print(json.dumps(gateway.list_jobs(status=args.status or None, limit=args.limit), ensure_ascii=False))
        return 0

    if args.command == "job":
        result = gateway.job_detail(args.job_id)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.command == "events":
        print(json.dumps({"ok": True, "events": gateway.store.list_events(args.job_id, limit=args.limit)}, ensure_ascii=False))
        return 0

    if args.command == "poll-once":
        result = gateway.poll_telegram_once(offset=args.offset, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.command == "work-once":
        print(json.dumps(gateway.process_next_job(), ensure_ascii=False))
        return 0

    if args.command == "loop":
        cycles = 0
        offset = args.offset
        while True:
            payload: dict[str, object] = {"ok": True, "cycle": cycles + 1}
            if args.poll_telegram:
                polled = gateway.poll_telegram_once(offset=offset, timeout=max(1, int(args.interval)))
                payload["telegram"] = polled
                if isinstance(polled.get("next_offset"), int):
                    offset = int(polled["next_offset"])
            payload["work"] = gateway.process_next_job()
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            cycles += 1
            if args.cycles and cycles >= args.cycles:
                return 0
            time.sleep(max(0.2, args.interval))

    if args.command == "approve":
        approval = gateway.resolve_approval(args.approval_id, "approved", args.reason)
        print(json.dumps({"ok": approval is not None, "approval": approval.to_dict() if approval else None}, ensure_ascii=False))
        return 0 if approval is not None else 1

    if args.command == "deny":
        approval = gateway.resolve_approval(args.approval_id, "denied", args.reason)
        print(json.dumps({"ok": approval is not None, "approval": approval.to_dict() if approval else None}, ensure_ascii=False))
        return 0 if approval is not None else 1

    if args.command == "cancel":
        result = gateway.cancel_job(args.job_id, args.reason)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.command == "retry":
        result = gateway.retry_job(args.job_id)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.command == "register-node":
        metadata = {}
        for item in args.metadata or []:
            if "=" in item:
                key, value = item.split("=", 1)
                metadata[key.strip()] = value.strip()
        if args.worker_url:
            metadata["worker_url"] = args.worker_url
        node = DoraNode(
            node_id=args.node_id,
            role=args.role,
            status=args.status,
            label=args.label or args.node_id,
            capabilities=list(args.capability or []),
            metadata=metadata,
        )
        print(json.dumps({"ok": True, "node": gateway.register_node(node)}, ensure_ascii=False))
        return 0

    if args.command == "unregister-node":
        result = gateway.unregister_node(args.node_id)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.command == "task":
        return _run_task_command(args, gateway)

    parser.print_help()
    return 1


def _run_task_command(args: argparse.Namespace, gateway: DoraGateway) -> int:
    store = gateway.store

    if args.task_command == "create":
        task = create_task(store, args.goal, project=args.project, role=args.role, permission_profile=args.profile)
        print(json.dumps({"ok": True, "task": task.to_dict()}, ensure_ascii=False))
        return 0

    if args.task_command == "plan":
        steps = None
        steps_raw = args.steps_json
        if not steps_raw and args.steps_file:
            try:
                with open(args.steps_file, "r", encoding="utf-8-sig") as f:
                    steps_raw = f.read()
            except OSError as exc:
                print(json.dumps({"ok": False, "error": f"could not read --steps-file: {exc}"}))
                return 1
        if steps_raw:
            try:
                steps = json.loads(steps_raw)
            except json.JSONDecodeError as exc:
                print(json.dumps({"ok": False, "error": f"invalid steps JSON: {exc}"}))
                return 1
        try:
            task = plan_task(store, args.task_id, steps=steps)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        except PlanningError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": task.status != "failed", "task": task.to_dict()}, ensure_ascii=False))
        return 0 if task.status != "failed" else 1

    if args.task_command == "run":
        try:
            task = run_task(store, args.task_id)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": task.status != "failed", "task": task.to_dict()}, ensure_ascii=False))
        return 0 if task.status != "failed" else 1

    if args.task_command == "resume":
        try:
            task = resume_task(store, args.task_id)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": task.status != "failed", "task": task.to_dict()}, ensure_ascii=False))
        return 0 if task.status != "failed" else 1

    if args.task_command == "status":
        task = store.get_task(args.task_id)
        if task is None:
            print(json.dumps({"ok": False, "error": "task not found", "task_id": args.task_id}))
            return 1
        print(json.dumps({"ok": True, "task": task.to_dict(), "events": store.list_events(args.task_id)}, ensure_ascii=False))
        return 0

    if args.task_command == "list":
        tasks = store.list_tasks(status=args.status or None, project=args.project or None, limit=args.limit)
        print(json.dumps({"ok": True, "tasks": tasks}, ensure_ascii=False))
        return 0

    if args.task_command == "cancel":
        try:
            task = cancel_task(store, args.task_id, args.reason)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": True, "task": task.to_dict()}, ensure_ascii=False))
        return 0

    if args.task_command == "approve":
        try:
            task = approve_task_step(store, args.task_id, args.approval_id, True, args.reason)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": task.status != "failed", "task": task.to_dict()}, ensure_ascii=False))
        return 0 if task.status != "failed" else 1

    if args.task_command == "deny":
        try:
            task = approve_task_step(store, args.task_id, args.approval_id, False, args.reason)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps({"ok": True, "task": task.to_dict()}, ensure_ascii=False))
        return 0

    print(json.dumps({"ok": False, "error": f"Unknown task command: {args.task_command}"}))
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
