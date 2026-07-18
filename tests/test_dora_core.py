import json
import pathlib
import sqlite3
import sys
import uuid

import pytest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from dora_core.contracts import DoraApproval, DoraEvent, DoraJob, DoraNode  # type: ignore  # noqa: E402
from dora_core.gateway import DoraGateway, GatewayConfig  # type: ignore  # noqa: E402
from dora_core.contracts import DoraResult  # type: ignore  # noqa: E402
from dora_core.orchestrator import create_task, plan_task as real_plan_task  # type: ignore  # noqa: E402
from dora_core.picoclaw_adapter import build_picoclaw_chat_args, parse_picoclaw_ndjson  # type: ignore  # noqa: E402
from dora_core.router import route_job  # type: ignore  # noqa: E402
from dora_core.store import DoraStore  # type: ignore  # noqa: E402
from dora_core.worker import DoraWorker, serve_worker  # type: ignore  # noqa: E402

import picoclaw  # type: ignore  # noqa: E402


def _workspace_tempdir(prefix: str) -> pathlib.Path:
    path = ROOT / "tmp_pytest" / f"{prefix}_{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sqlite_tempdir_or_skip(prefix: str) -> pathlib.Path:
    path = _workspace_tempdir(prefix)
    try:
        with sqlite3.connect(path / "probe.db") as con:
            con.execute("CREATE TABLE probe (id TEXT PRIMARY KEY)")
    except sqlite3.OperationalError as exc:
        pytest.skip(f"sqlite unavailable in this sandbox filesystem: {exc}")
    return path


def test_dora_job_validation_and_picoclaw_event_mapping():
    job = DoraJob.from_dict({"input": "ping", "source": "desktop"})
    assert job.version == "1.0"
    assert job.input == "ping"

    event = DoraEvent.from_picoclaw({"type": "final", "response": "pong", "tier": 0}, job_id=job.id)
    assert event.job_id == job.id
    assert event.type == "final"
    assert event.payload["response"] == "pong"


def test_picoclaw_adapter_builds_args_and_parses_ndjson():
    job = DoraJob(
        input="hello",
        role="project-manager",
        metadata={"session_id": "sess_1", "max_mode": True, "max_provider": "gemini", "no_history": True},
    )
    assert build_picoclaw_chat_args(job) == [
        "chat",
        "--message",
        "hello",
        "--role",
        "project-manager",
        "--stream",
        "--session-id",
        "sess_1",
        "--max",
        "--max-provider",
        "gemini",
        "--no-history",
    ]

    events = parse_picoclaw_ndjson(
        ['{"type":"thinking","response":"x"}', "non-json", '{"type":"final","response":"ok","tier":3}'],
        job_id=job.id,
    )
    assert [event.type for event in events] == ["thinking", "final"]


def test_dora_router_local_gateway_worker_and_approval():
    local = DoraNode(node_id="dora-desktop", role="local", capabilities=["local_chat"], status="online")
    gateway = DoraNode(node_id="notebook-gateway", role="gateway", capabilities=["telegram", "documents"], status="online")
    worker = DoraNode(node_id="desktop-worker", role="worker", capabilities=["gpu", "heavy_rag"], status="online")

    assert route_job(DoraJob(input="resuma isto"), nodes=[local]).target == "local"
    assert route_job(DoraJob(input="crie doc", source="telegram"), nodes=[local, gateway]).target == "gateway"
    assert route_job(DoraJob(input="RAG pesado com GPU", required_capabilities=["heavy_rag"]), nodes=[local, worker]).target == "worker"

    sensitive = route_job(DoraJob(input="execute powershell", required_capabilities=["shell"]), nodes=[local])
    assert "shell" in sensitive.required_approvals
    assert "sensitive_intent" in sensitive.required_approvals


def test_dora_store_persists_jobs_events_and_approvals():
    tmp_path = _sqlite_tempdir_or_skip("dora_store")
    store = DoraStore(tmp_path / "dora.db")
    job = DoraJob(input="organize minhas prioridades", source="telegram")
    store.save_job(job)
    assert store.get_job(job.id).input == job.input  # type: ignore[union-attr]

    event = DoraEvent.from_picoclaw({"type": "final", "response": "ok"}, job_id=job.id)
    store.save_event(event)

    approval = DoraApproval(job_id=job.id, action="shell", params={"command": "echo ok"})
    store.save_approval(approval)

    listed = store.list_jobs()
    assert listed[0]["id"] == job.id
    store.update_job_status(job.id, "completed")
    assert store.get_job(job.id).status == "completed"  # type: ignore[union-attr]
    assert store.count_jobs_by_status()["completed"] == 1

    node = DoraNode(node_id="worker", role="worker", capabilities=["gpu"], status="online")
    store.save_node(node)
    assert store.list_nodes()[0]["node_id"] == "worker"


def test_dora_store_claims_queued_job_once():
    tmp_path = _sqlite_tempdir_or_skip("dora_store_claim")
    store = DoraStore(tmp_path / "dora.db")
    job = DoraJob(input="claim me")
    store.save_job(job)

    claimed = store.claim_job(job.id)
    second = store.claim_job(job.id)

    assert claimed is not None
    assert claimed.status == "running"
    assert second is None
    assert store.get_job(job.id).status == "running"  # type: ignore[union-attr]


def test_dora_store_records_failure_and_retry_metadata():
    tmp_path = _sqlite_tempdir_or_skip("dora_store_failure")
    store = DoraStore(tmp_path / "dora.db")
    job = DoraJob(input="retry me")
    store.save_job(job)

    failed_job, should_retry = store.record_job_failure(job.id, "network down", max_retries=1)
    final_job, final_retry = store.record_job_failure(job.id, "still down", max_retries=1)

    assert should_retry is True
    assert failed_job is not None
    assert failed_job.status == "queued"
    assert failed_job.metadata["retry_count"] == 1
    assert final_retry is False
    assert final_job is not None
    assert final_job.status == "failed"
    assert final_job.metadata["failure_reason"] == "still down"


def test_dora_store_cancel_and_retry_job():
    tmp_path = _sqlite_tempdir_or_skip("dora_store_cancel_retry")
    store = DoraStore(tmp_path / "dora.db")
    job = DoraJob(input="admin me")
    store.save_job(job)

    canceled = store.cancel_job(job.id, reason="cleanup")
    retried = store.retry_job(job.id)

    assert canceled is not None
    assert canceled.status == "canceled"
    assert canceled.metadata["canceled_reason"] == "cleanup"
    assert retried is not None
    assert retried.status == "queued"


def test_dora_store_refreshes_online_node_heartbeat():
    tmp_path = _sqlite_tempdir_or_skip("dora_store_node_heartbeat")
    store = DoraStore(tmp_path / "dora.db")
    node = DoraNode(node_id="worker", role="worker", capabilities=["gpu"], status="online", last_heartbeat=1)
    store.save_node(node)

    saved = store.list_nodes()[0]

    assert saved["last_heartbeat"] > 1


def test_gateway_enqueues_jobs_and_builds_telegram_jobs():
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    job = DoraJob(input="crie um documento", source="telegram", required_capabilities=["documents"])
    result = gateway.enqueue_job(job)
    assert result["job"]["id"] == job.id
    assert result["decision"]["target"] == "gateway"

    telegram_job = gateway.job_from_telegram_message({"message_id": 1, "text": "ping", "chat": {"id": 123}})
    assert telegram_job is not None
    assert telegram_job.source == "telegram"
    assert telegram_job.metadata["telegram_chat_id"] == "123"

    assert gateway.telegram_get_updates()["ok"] is False


def test_gateway_job_admin_operations(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_admin")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    monkeypatch.setattr(gateway, "telegram_send_message", lambda _chat_id, _text: {"ok": True})
    job = DoraJob(input="cleanup target", source="telegram", metadata={"telegram_chat_id": "123"})
    gateway.enqueue_job(job)

    listed = gateway.list_jobs()
    detail = gateway.job_detail(job.id)
    canceled = gateway.cancel_job(job.id, "smoke cleanup")
    retried = gateway.retry_job(job.id)

    assert listed["jobs"][0]["id"] == job.id
    assert detail["job"]["id"] == job.id
    assert canceled["job"]["status"] == "canceled"
    assert retried["job"]["status"] == "queued"
    assert [event["type"] for event in gateway.store.list_events(job.id)] == ["job_canceled", "job_retried"]


def test_gateway_unregisters_non_gateway_nodes():
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_unregister_node")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    gateway.register_node(DoraNode(node_id="desktop-worker", role="worker", capabilities=["gpu"], status="online"))

    removed = gateway.unregister_node("desktop-worker")
    blocked = gateway.unregister_node("notebook-gateway")

    assert removed["ok"] is True
    assert blocked["ok"] is False
    assert all(node["node_id"] != "desktop-worker" for node in gateway.store.list_nodes())


def test_gateway_requests_approval_and_requeues_after_approval():
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_approval")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    job = DoraJob(input="execute powershell echo ok", source="telegram", required_capabilities=["shell"])
    gateway.enqueue_job(job)

    result = gateway.process_next_job()
    assert result["processed"] is True
    assert result["approvals"]
    approval_ids = [approval["id"] for approval in result["approvals"]]
    assert gateway.store.get_job(job.id).status == "awaiting_approval"  # type: ignore[union-attr]

    gateway.resolve_approval(approval_ids[0], "approved", "ok")
    assert gateway.store.get_job(job.id).status == "awaiting_approval"  # type: ignore[union-attr]
    for approval_id in approval_ids[1:]:
        gateway.resolve_approval(approval_id, "approved", "ok")
    assert gateway.store.get_job(job.id).status == "queued"  # type: ignore[union-attr]


def test_gateway_executes_after_required_approvals(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_approval_exec")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    job = DoraJob(input="execute powershell echo ok", source="telegram", required_capabilities=["shell"])
    gateway.enqueue_job(job)
    approval_result = gateway.process_next_job()

    for approval in approval_result["approvals"]:
        gateway.resolve_approval(approval["id"], "approved", "ok")

    def fake_run_picoclaw_job(job_arg):
        return DoraResult(job_id=job_arg.id, success=True, response="approved run", events=[])

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module, "run_picoclaw_job", fake_run_picoclaw_job)
    result = gateway.process_next_job()

    assert result["processed"] is True
    assert result["result"]["response"] == "approved run"
    assert gateway.store.get_job(job.id).status == "completed"  # type: ignore[union-attr]


def test_gateway_processes_simple_job_with_local_adapter(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_work")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    job = DoraJob(input="ping", source="telegram")
    gateway.enqueue_job(job)

    def fake_run_picoclaw_job(job_arg):
        event = DoraEvent.from_picoclaw({"type": "final", "response": "pong"}, job_id=job_arg.id)
        return DoraResult(job_id=job_arg.id, success=True, response="pong", events=[event.to_dict()])

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module, "run_picoclaw_job", fake_run_picoclaw_job)
    result = gateway.process_next_job()
    assert result["processed"] is True
    assert result["result"]["response"] == "pong"
    assert gateway.store.get_job(job.id).status == "completed"  # type: ignore[union-attr]
    assert gateway.store.list_events(job.id)


def test_worker_processes_worker_routed_job(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_worker_work")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    worker = DoraWorker(gateway)
    job = DoraJob(input="rode RAG pesado com GPU", source="desktop", required_capabilities=["heavy_rag"])
    gateway.enqueue_job(job)

    def fake_run_worker_job(job_arg, timeout=300):
        event = DoraEvent.from_picoclaw({"type": "final", "response": "heavy done"}, job_id=job_arg.id)
        return DoraResult(job_id=job_arg.id, success=True, response="heavy done", events=[event.to_dict()])

    import dora_core.worker as worker_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(worker_module, "run_worker_job", fake_run_worker_job)
    result = worker.work_once()
    assert result["processed"] is True
    assert result["result"]["response"] == "heavy done"
    assert gateway.store.get_job(job.id).status == "completed"  # type: ignore[union-attr]


def test_gateway_handles_telegram_approval_commands(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_telegram_approval")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})

    job = DoraJob(input="execute powershell", source="telegram", required_capabilities=["shell"])
    gateway.enqueue_job(job)
    result = gateway.process_next_job()
    approval_id = result["approvals"][0]["id"]

    handled = gateway.handle_telegram_message({"text": f"/approve {approval_id}", "chat": {"id": 123}})
    assert handled is not None
    assert handled["type"] == "approval"
    assert gateway.store.get_approval(approval_id).status == "approved"  # type: ignore[union-attr]
    assert messages[-1][0] == "123"


def test_gateway_handles_telegram_status_and_jobs_commands(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_telegram_admin")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})
    job = DoraJob(input="admin from telegram", source="telegram")
    gateway.enqueue_job(job)

    status = gateway.handle_telegram_message({"text": "/status", "chat": {"id": 123}})
    jobs = gateway.handle_telegram_message({"text": "/jobs queued", "chat": {"id": 123}})

    assert status is not None
    assert status["type"] == "status"
    assert jobs is not None
    assert jobs["type"] == "jobs"
    assert "Dora Gateway online" in messages[-2][1]
    assert job.id in messages[-1][1]


def test_gateway_persists_telegram_offset(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_telegram_offset")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    seen_offsets: list[int | None] = []

    def fake_get_updates(offset=None, timeout=25):
        seen_offsets.append(offset)
        return {
            "ok": True,
            "result": [
                {"update_id": 41, "message": {"message_id": 1, "text": "ping", "chat": {"id": 123}}},
            ],
        }

    monkeypatch.setattr(gateway, "telegram_get_updates", fake_get_updates)
    first = gateway.poll_telegram_once(timeout=1)
    second = gateway.poll_telegram_once(timeout=1)

    assert first["next_offset"] == 42
    assert second["next_offset"] == 42
    assert seen_offsets == [None, 42]
    assert gateway.store.get_state("telegram_offset") == 42


def test_gateway_dispatches_worker_job_over_http(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_worker_http")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="", worker_token="secret"))
    gateway.register_node(
        DoraNode(
            node_id="desktop-worker",
            role="worker",
            capabilities=["gpu", "heavy_rag"],
            status="online",
            metadata={"worker_url": "http://worker.local:8765"},
        )
    )
    job = DoraJob(input="rode RAG pesado com GPU", source="desktop", required_capabilities=["heavy_rag"])
    gateway.enqueue_job(job)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(
                {
                    "ok": True,
                    "result": {
                        "job_id": job.id,
                        "success": True,
                        "response": "remote done",
                        "events": [],
                    },
                }
            ).encode("utf-8")

    called = {}

    def fake_urlopen(request, timeout=0):
        called["url"] = request.full_url
        called["body"] = json.loads(request.data.decode("utf-8"))
        called["authorization"] = request.headers.get("Authorization")
        return FakeResponse()

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module.urllib.request, "urlopen", fake_urlopen)
    result = gateway.process_next_job()

    assert result["processed"] is True
    assert called["url"] == "http://worker.local:8765/run"
    assert called["body"]["job"]["id"] == job.id
    assert called["authorization"] == "Bearer secret"
    assert result["result"]["response"] == "remote done"
    assert gateway.store.get_job(job.id).status == "completed"  # type: ignore[union-attr]


def test_gateway_runtime_status_refreshes_worker_health(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_worker_health")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token=""))
    gateway.register_node(
        DoraNode(
            node_id="desktop-worker",
            role="worker",
            capabilities=["heavy_rag"],
            status="unknown",
            metadata={"worker_url": "http://worker.local:8765"},
        )
    )

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(
                {
                    "ok": True,
                    "node": {
                        "node_id": "desktop-worker",
                        "role": "worker",
                        "capabilities": ["heavy_rag", "gpu"],
                        "status": "online",
                        "label": "Desktop Worker",
                        "last_heartbeat": 123,
                        "metadata": {},
                    },
                }
            ).encode("utf-8")

    def fake_urlopen(url, timeout=0):
        assert url == "http://worker.local:8765/status"
        return FakeResponse()

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module.urllib.request, "urlopen", fake_urlopen)
    status = gateway.runtime_status()
    worker = next(node for node in status["nodes"] if node["node_id"] == "desktop-worker")

    assert worker["status"] == "online"
    assert "gpu" in worker["capabilities"]
    assert worker["last_heartbeat"] >= 123



def test_gateway_marks_stale_db_worker_offline():
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_stale_worker")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="", node_stale_ms=1))
    node = DoraNode(node_id="desktop-worker", role="worker", capabilities=["heavy_rag"], status="online", last_heartbeat=1)
    gateway.register_node(node)

    # Look up by node_id rather than assuming list_nodes()[0] is desktop-worker: ORDER BY
    # updated_at DESC does not guarantee a stable tie-break when both nodes are registered
    # within the same millisecond.
    stale_payload = next(n for n in gateway.store.list_nodes() if n["node_id"] == "desktop-worker")
    stale_payload["last_heartbeat"] = 1
    with sqlite3.connect(tmp_path / "gateway.db") as con:
        con.execute("UPDATE nodes SET payload = ? WHERE id = ?", (json.dumps(stale_payload), "desktop-worker"))

    status = gateway.runtime_status()
    worker = next(item for item in status["nodes"] if item["node_id"] == "desktop-worker")

    assert worker["status"] == "offline"
    assert worker["metadata"]["last_health_error"] == "heartbeat stale"

def test_gateway_requeues_worker_dispatch_failures_until_retry_limit(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_worker_retry")
    gateway = DoraGateway(
        GatewayConfig(
            store_path=str(tmp_path / "gateway.db"),
            telegram_token="",
            max_retries=1,
        )
    )
    gateway.register_node(
        DoraNode(
            node_id="desktop-worker",
            role="worker",
            capabilities=["heavy_rag"],
            status="online",
            metadata={"worker_url": "http://worker.local:8765"},
        )
    )
    job = DoraJob(input="rode RAG pesado com GPU", source="desktop", required_capabilities=["heavy_rag"])
    gateway.enqueue_job(job)

    def fake_urlopen(_request, timeout=0):
        raise TimeoutError("worker timed out")

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module.urllib.request, "urlopen", fake_urlopen)
    first = gateway.process_next_job()
    second = gateway.process_next_job()
    stored = gateway.store.get_job(job.id)

    assert first["processed"] is False
    assert first["reason"] == "worker dispatch failed; job requeued"
    assert second["processed"] is True
    assert stored is not None
    assert stored.status == "failed"
    assert stored.metadata["retry_count"] == 2
    assert stored.metadata["failure_reason"] == "worker timed out"
    assert gateway.store.list_events(job.id)


def test_gateway_cloud_runs_after_cloud_approval(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_cloud")
    gateway = DoraGateway(
        GatewayConfig(
            store_path=str(tmp_path / "gateway.db"),
            telegram_token="",
            cloud_available=True,
            cloud_provider="openrouter",
        )
    )
    job = DoraJob(input="rode RAG pesado com GPU", source="desktop", required_capabilities=["heavy_rag"])
    gateway.enqueue_job(job)
    approval_result = gateway.process_next_job()
    assert approval_result["approvals"][0]["action"] == "cloud"
    assert approval_result["approvals"][0]["params"]["provider"] == "openrouter"
    assert approval_result["approvals"][0]["params"]["estimated_cost_usd"] > 0

    gateway.resolve_approval(approval_result["approvals"][0]["id"], "approved", "ok")

    def fake_run_picoclaw_job(job_arg):
        assert job_arg.metadata["max_mode"] is True
        assert job_arg.metadata["max_provider"] == "openrouter"
        return DoraResult(job_id=job_arg.id, success=True, response="cloud done", provider="openrouter", model="test")

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(gateway_module, "run_picoclaw_job", fake_run_picoclaw_job)
    result = gateway.process_next_job()

    assert result["processed"] is True
    assert result["result"]["response"] == "cloud done"
    assert result["result"]["provider"] == "openrouter"
    assert gateway.store.get_job(job.id).status == "completed"  # type: ignore[union-attr]


def test_gateway_remote_task_via_telegram_runs_safe_step_immediately(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_remote_task_safe")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    def fake_plan(store, task_id):
        return real_plan_task(
            store, task_id,
            steps=[{"description": "read notes", "tool": "file_read", "tool_args": {"path": "notes.txt"}}],
        )

    monkeypatch.setattr(gateway_module, "plan_task", fake_plan)
    monkeypatch.setattr(picoclaw, "_dispatch_tool", lambda name, args, role: {"content": "ok"})

    handled = gateway.handle_telegram_message({"text": "/task resuma minhas notas", "chat": {"id": 123}})

    assert handled is not None
    assert handled["type"] == "task"
    assert handled["task"]["status"] == "completed"
    assert handled["task"]["permission_profile"] == "research"
    assert handled["task"]["project"] == "remote"
    assert "concluida" in messages[-1][1]


def test_gateway_remote_task_blocks_then_completes_after_telegram_approval(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_remote_task_approval")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    def fake_plan(store, task_id):
        return real_plan_task(
            store, task_id,
            steps=[{"description": "escrever resumo", "tool": "file_write", "tool_args": {"path": "out.txt", "content": "x"}}],
        )

    monkeypatch.setattr(gateway_module, "plan_task", fake_plan)
    # Force this step to land on "needs_approval" regardless of the real research-profile
    # policy (which currently hard-blocks write_scoped) so the approval round-trip is exercised.
    monkeypatch.setattr(picoclaw, "resolve_tool_decision", lambda *a, **k: "needs_approval")
    monkeypatch.setattr(picoclaw, "_dispatch_tool", lambda name, args, role: {"written": True})

    handled = gateway.handle_telegram_message({"text": "/task escreva um resumo em out.txt", "chat": {"id": 123}})
    assert handled["type"] == "task"
    task = handled["task"]
    assert task["status"] == "blocked"
    assert task["permission_profile"] == "research"
    approval_id = task["steps"][0]["approval_id"]
    assert approval_id
    assert "aguardando aprovacao" in messages[-1][1]
    assert f"/approve {approval_id}" in messages[-1][1]

    approved = gateway.handle_telegram_message({"text": f"/approve {approval_id}", "chat": {"id": 123}})
    assert approved["type"] == "task_approval"
    assert approved["task"]["status"] == "completed"
    assert "concluida" in messages[-1][1]
    assert gateway.store.get_approval(approval_id).status == "approved"  # type: ignore[union-attr]


def test_gateway_remote_task_denied_via_telegram_fails_task(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_remote_task_denied")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})

    import dora_core.gateway as gateway_module  # type: ignore  # noqa: E402

    def fake_plan(store, task_id):
        return real_plan_task(
            store, task_id,
            steps=[{"description": "escrever resumo", "tool": "file_write", "tool_args": {"path": "out.txt", "content": "x"}}],
        )

    monkeypatch.setattr(gateway_module, "plan_task", fake_plan)
    monkeypatch.setattr(picoclaw, "resolve_tool_decision", lambda *a, **k: "needs_approval")

    handled = gateway.handle_telegram_message({"text": "/task escreva um resumo em out.txt", "chat": {"id": 123}})
    approval_id = handled["task"]["steps"][0]["approval_id"]

    denied = gateway.handle_telegram_message({"text": f"/deny {approval_id}", "chat": {"id": 123}})
    assert denied["type"] == "task_approval"
    assert denied["task"]["status"] == "failed"
    assert "falhou" in messages[-1][1]


def test_gateway_cancels_remote_task_via_telegram(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_cancel_task")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})
    task = create_task(gateway.store, "algo remoto", project="remote", role="developer", permission_profile="research")

    handled = gateway.handle_telegram_message({"text": f"/cancel {task.id}", "chat": {"id": 123}})

    assert handled["type"] == "task_canceled"
    assert handled["task"]["status"] == "canceled"
    assert "cancelada" in messages[-1][1]


def test_gateway_cancel_falls_back_to_job_when_id_is_not_a_task(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_cancel_job_fallback")
    gateway = DoraGateway(GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test"))
    monkeypatch.setattr(gateway, "telegram_send_message", lambda _chat_id, _text: {"ok": True})
    job = DoraJob(input="ping", source="telegram", metadata={"telegram_chat_id": "123"})
    gateway.enqueue_job(job)

    handled = gateway.handle_telegram_message({"text": f"/cancel {job.id}", "chat": {"id": 123}})

    assert handled["type"] == "job_canceled"
    assert gateway.store.get_job(job.id).status == "canceled"  # type: ignore[union-attr]


def test_gateway_rate_limits_telegram_messages_per_chat(monkeypatch):
    tmp_path = _sqlite_tempdir_or_skip("dora_gateway_rate_limit")
    gateway = DoraGateway(
        GatewayConfig(store_path=str(tmp_path / "gateway.db"), telegram_token="test", telegram_rate_limit_per_minute=2)
    )
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(gateway, "telegram_send_message", lambda chat_id, text: messages.append((chat_id, text)) or {"ok": True})

    first = gateway.handle_telegram_message({"text": "/status", "chat": {"id": 123}})
    second = gateway.handle_telegram_message({"text": "/status", "chat": {"id": 123}})
    third = gateway.handle_telegram_message({"text": "/status", "chat": {"id": 123}})
    other_chat = gateway.handle_telegram_message({"text": "/status", "chat": {"id": 456}})

    assert first["type"] == "status"
    assert second["type"] == "status"
    assert third["type"] == "rate_limited"
    assert other_chat["type"] == "status"
    assert "Muitas mensagens" in messages[-2][1]


def test_worker_http_rejects_missing_token(monkeypatch):
    captured: dict[str, object] = {}

    class FakeServer:
        def __init__(self, address, handler):
            captured["address"] = address
            captured["handler"] = handler

        def serve_forever(self):
            return None

    import dora_core.worker as worker_module  # type: ignore  # noqa: E402

    monkeypatch.setattr(worker_module, "ThreadingHTTPServer", FakeServer)
    serve_worker(token="secret")
    handler_cls = captured["handler"]

    class FakeHandler(handler_cls):  # type: ignore[misc, valid-type]
        def __init__(self, authorization: str = ""):
            self.path = "/run"
            self.headers = {"Authorization": authorization, "Content-Length": "0"}
            self.sent: tuple[int, dict] | None = None

        def _send_json(self, status: int, payload: dict) -> None:
            self.sent = (status, payload)

    handler = FakeHandler()
    handler.do_POST()

    assert handler.sent == (401, {"ok": False, "error": "unauthorized"})
