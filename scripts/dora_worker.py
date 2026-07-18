from __future__ import annotations

import argparse
import json
import sys
import time

from dora_core.contracts import DoraJob
from dora_core.gateway import DoraGateway, GatewayConfig
from dora_core.worker import DoraWorker, default_worker_node, run_worker_job, serve_worker

# Windows stdout defaults to the legacy system codepage, not UTF-8 - printing
# json.dumps(..., ensure_ascii=False) without this silently mangles non-ASCII
# output on its way out (see scripts/sourceclaw.py, WP-20).
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dora-worker")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("status")
    register_parser = subparsers.add_parser("register")
    register_parser.add_argument("--db", default="")
    register_parser.add_argument("--worker-url", default="")
    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8765)
    serve_parser.add_argument("--token", default="", help="Overrides DORA_WORKER_TOKEN for this process")
    work_parser = subparsers.add_parser("work-once")
    work_parser.add_argument("--db", default="")
    work_parser.add_argument("--timeout", type=int, default=300)
    loop_parser = subparsers.add_parser("loop")
    loop_parser.add_argument("--db", default="")
    loop_parser.add_argument("--timeout", type=int, default=300)
    loop_parser.add_argument("--interval", type=float, default=5.0)
    loop_parser.add_argument("--cycles", type=int, default=0, help="0 runs forever")
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--job-json", required=True)
    run_parser.add_argument("--timeout", type=int, default=300)

    args = parser.parse_args(argv)

    if args.command == "status":
        print(json.dumps(default_worker_node().to_dict(), ensure_ascii=False))
        return 0

    if args.command == "register":
        config = GatewayConfig.from_env()
        if args.db:
            config.store_path = args.db
        gateway = DoraGateway(config)
        node = default_worker_node()
        if args.worker_url:
            node.metadata["worker_url"] = args.worker_url
        print(json.dumps({"ok": True, "node": gateway.register_node(node)}, ensure_ascii=False))
        return 0

    if args.command == "serve":
        serve_worker(host=args.host, port=args.port, token=args.token or None)
        return 0

    if args.command == "work-once":
        config = GatewayConfig.from_env()
        if args.db:
            config.store_path = args.db
        gateway = DoraGateway(config)
        worker = DoraWorker(gateway)
        print(json.dumps(worker.work_once(timeout=args.timeout), ensure_ascii=False))
        return 0

    if args.command == "loop":
        config = GatewayConfig.from_env()
        if args.db:
            config.store_path = args.db
        gateway = DoraGateway(config)
        worker = DoraWorker(gateway)
        cycles = 0
        while True:
            print(json.dumps({"ok": True, "cycle": cycles + 1, "work": worker.work_once(timeout=args.timeout)}, ensure_ascii=False), flush=True)
            cycles += 1
            if args.cycles and cycles >= args.cycles:
                return 0
            time.sleep(max(0.2, args.interval))

    if args.command == "run":
        job = DoraJob.from_dict(json.loads(args.job_json))
        result = run_worker_job(job, timeout=args.timeout)
        print(json.dumps(result.to_dict(), ensure_ascii=False))
        return 0 if result.success else 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
