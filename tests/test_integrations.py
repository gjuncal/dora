import json
import pathlib
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gogcli_client  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402
import vja_client  # type: ignore  # noqa: E402


class _FakeResponse:
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self._payload = payload
        self.ok = 200 <= status_code < 300
        self.text = json.dumps(payload) if not isinstance(payload, str) else payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def test_parse_tool_calls_from_text_supports_action_params_format():
    content = """
Antes de responder:
<<TOOL_CALL>>
{"action":"task_create","params":{"title":"Criar baseline","project_id":"1","due_date":"2026-04-07"}}
<</TOOL_CALL>>
"""
    parsed = picoclaw._parse_tool_calls_from_text(content)
    assert parsed == [
        {
            "name": "task_create",
            "args": {
                "title": "Criar baseline",
                "project_id": "1",
                "due_date": "2026-04-07",
            },
        }
    ]


def test_chat_rebuilds_messages_with_tool_followup(monkeypatch):
    calls = []
    responses = [
        {
            "content": "Vou ler o arquivo.",
            "tool_calls": [{"name": "file_read", "args": {"path": "package.json"}}],
        },
        {
            "content": "O nome do projeto é toneclaw.",
            "tool_calls": [],
        },
    ]

    monkeypatch.setattr(picoclaw, "_load_openclaw_tiers", lambda: {})
    monkeypatch.setattr(
        picoclaw,
        "_choose_initial_local_model",
        lambda role, complexity_score, openclaw_tiers, message: ("gemma4:e4b", "B"),
    )
    monkeypatch.setattr(picoclaw, "_load_tool_schemas", lambda _role: [])
    monkeypatch.setattr(
        picoclaw,
        "_load_loop_limits",
        lambda: {
            "max_tool_iterations": 3,
            "max_tools_per_iteration": 5,
            "tool_timeout_seconds": 30,
            "max_consecutive_tool_failures": 3,
        },
    )
    monkeypatch.setattr(picoclaw, "_telemetry_log_request", lambda **_kwargs: None)
    monkeypatch.setattr(
        picoclaw,
        "execute_tool_call",
        lambda name, args, role, iteration=1, permission_profile=None: {
            "output": {"content": '{"name":"toneclaw"}'},
            "success": True,
            "blocked": False,
            "denied": False,
        },
    )

    def fake_chat_once(messages, model, tool_schemas, timeout_seconds, options=None):
        calls.append(messages)
        return responses[len(calls) - 1]

    monkeypatch.setattr(picoclaw, "_chat_ollama_once", fake_chat_once)

    result = picoclaw.chat(
        "Leia o package.json e diga o nome do projeto.",
        "developer",
        stream=False,
        persist=False,
    )

    assert result is not None
    assert result["response"] == "O nome do projeto é toneclaw."
    assert len(calls) == 2
    second_messages = calls[1]
    assert second_messages[-1]["role"] == "user"
    assert "Tool execution results:" in second_messages[-1]["content"]
    assert "file_read" in second_messages[-1]["content"]
    assert not any(message.get("role") == "tool" for message in second_messages)


def test_history_raw_tool_call_is_not_treated_as_executed(monkeypatch):
    session = {
        "turns": [
            {
                "user": "crie uma planilha",
                "assistant": (
                    "<<TOOL_CALL>>\n"
                    '{"action":"excel_create","params":{"path":"~/Desktop/demo.xlsx","rows":[]}}\n'
                    "<</TOOL_CALL>>"
                ),
            }
        ]
    }

    monkeypatch.setattr(picoclaw, "_load_system_prompt", lambda _role: "system")
    monkeypatch.setattr(picoclaw, "_load_memory_context", lambda: ("", {}))
    monkeypatch.setattr(picoclaw, "_selected_skills_context", lambda _role, _message, _session_id: "")
    monkeypatch.setattr(picoclaw, "sessions_get", lambda _session_id: session)

    messages = picoclaw._build_messages("developer", "onde esta o arquivo?", "sess_demo")
    assistant_history = [m for m in messages if m["role"] == "assistant"][0]["content"]

    assert "Unverified tool call notice" in assistant_history
    assert "Treat that action as NOT executed" in assistant_history
    assert "demo.xlsx" in assistant_history


def test_dispatch_sidecar_vja_create_passes_rich_task_fields(monkeypatch):
    captured = {}

    def fake_run(cmd, capture_output, text, timeout):
        captured["cmd"] = cmd
        return type(
            "Proc",
            (),
            {
                "returncode": 0,
                "stdout": json.dumps(
                    {
                        "ok": True,
                        "configured": True,
                        "reachable": True,
                        "message": "Task created.",
                        "data": {"id": 42, "title": "Criar baseline"},
                    }
                ),
                "stderr": "",
            },
        )()

    monkeypatch.setattr(picoclaw, "_resolve_executable", lambda name: name if name == "vja" else None)
    monkeypatch.setattr("subprocess.run", fake_run)

    result = picoclaw._dispatch_sidecar_vja_create(
        {
            "title": "Criar baseline",
            "project_id": "1",
            "priority": 4,
            "description": "Coletar métricas iniciais",
            "due_date": "2026-04-07",
        }
    )

    assert captured["cmd"] == [
        "vja",
        "add",
        "Criar baseline",
        "--project",
        "1",
        "--priority",
        "4",
        "--description",
        "Coletar métricas iniciais",
        "--due",
        "2026-04-07",
    ]
    assert result["created"] is True
    assert result["task"]["id"] == 42


def test_vja_client_projects_calls_vikunja_projects_endpoint(monkeypatch):
    monkeypatch.setenv("VIKUNJA_API_URL", "http://vikunja.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "secret-token")

    def fake_request(method, url, headers, params=None, json=None, timeout=20):
        assert method == "GET"
        assert url == "http://vikunja.local/api/v1/projects"
        assert headers["Authorization"] == "Bearer secret-token"
        return _FakeResponse(200, [{"id": 1, "title": "ToneClaw"}])

    monkeypatch.setattr(vja_client.requests, "request", fake_request)

    result = vja_client._cmd_projects()

    assert result["ok"] is True
    assert result["configured"] is True
    assert result["reachable"] is True
    assert result["data"][0]["title"] == "ToneClaw"


def test_vja_client_get_fetches_single_task(monkeypatch):
    monkeypatch.setenv("VIKUNJA_API_URL", "http://vikunja.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "secret-token")

    def fake_request(method, url, headers, params=None, json=None, timeout=20):
        assert method == "GET"
        assert url == "http://vikunja.local/api/v1/tasks/42"
        return _FakeResponse(200, {"id": 42, "title": "Write chapter 3", "priority": 2, "done": False})

    monkeypatch.setattr(vja_client.requests, "request", fake_request)

    result = vja_client._cmd_get("42")
    assert result["ok"] is True
    assert result["data"]["title"] == "Write chapter 3"


def test_vja_client_update_merges_fields_into_existing_task(monkeypatch):
    monkeypatch.setenv("VIKUNJA_API_URL", "http://vikunja.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "secret-token")

    calls = []

    def fake_request(method, url, headers, params=None, json=None, timeout=20):
        calls.append((method, url, json))
        if method == "GET":
            return _FakeResponse(200, {"id": 42, "title": "Old title", "priority": 1, "done": False, "due_date": ""})
        assert method == "POST"
        assert url == "http://vikunja.local/api/v1/tasks/42"
        # The full merged task must be sent back, not just the changed fields.
        assert json["title"] == "New title"
        assert json["priority"] == 5
        assert json["id"] == 42
        return _FakeResponse(200, json)

    monkeypatch.setattr(vja_client.requests, "request", fake_request)

    result = vja_client._cmd_update("42", ["update", "42", "--title", "New title", "--priority", "5"])
    assert result["ok"] is True
    assert result["data"]["title"] == "New title"
    assert result["data"]["priority"] == 5
    assert len(calls) == 2


def test_vja_client_update_can_mark_done_and_clear_due_date(monkeypatch):
    monkeypatch.setenv("VIKUNJA_API_URL", "http://vikunja.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "secret-token")

    def fake_request(method, url, headers, params=None, json=None, timeout=20):
        if method == "GET":
            return _FakeResponse(200, {"id": 7, "title": "T", "due_date": "2026-01-01T00:00:00Z", "done": False})
        assert json["done"] is True
        assert json["due_date"] == ""
        return _FakeResponse(200, json)

    monkeypatch.setattr(vja_client.requests, "request", fake_request)

    result = vja_client._cmd_update("7", ["update", "7", "--done", "true", "--due", ""])
    assert result["ok"] is True
    assert result["data"]["done"] is True


def test_vja_client_update_missing_task_id_errors(monkeypatch):
    monkeypatch.setenv("VIKUNJA_API_URL", "http://vikunja.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "secret-token")
    result = vja_client._cmd_update("", ["update", ""])
    assert result["ok"] is False
    assert "Missing task id" in result["error"]


def test_gogcli_client_calendar_list_refreshes_token_and_calls_google_api(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "refresh-token")
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "primary")

    def fake_post(url, data, timeout):
        assert url == gogcli_client.TOKEN_URL
        assert data["client_id"] == "client-id"
        assert data["refresh_token"] == "refresh-token"
        return _FakeResponse(200, {"access_token": "access-token", "expires_in": 3600})

    def fake_get(url, headers, params, timeout):
        assert "calendar/v3/calendars/primary/events" in url
        assert headers["Authorization"] == "Bearer access-token"
        assert params["singleEvents"] == "true"
        return _FakeResponse(200, {"items": [{"id": "1", "summary": "Daily sync"}]})

    monkeypatch.setattr(gogcli_client.requests, "post", fake_post)
    monkeypatch.setattr(gogcli_client.requests, "get", fake_get)

    result = gogcli_client._cmd_calendar_list(3)

    assert result["ok"] is True
    assert result["configured"] is True
    assert result["reachable"] is True
    assert result["data"][0]["summary"] == "Daily sync"
