from __future__ import annotations

import pathlib
import sys
import json

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.safety.policy import classify_tool_call, load_policy  # type: ignore  # noqa: E402
import picoclaw  # type: ignore  # noqa: E402


POLICY = {
    "safe": ["file_read", "git_diff", "run_tests"],
    "needs_approval": ["file_write", "shell", "apply_patch", "excel_create", "word_create"],
    "blocked_path_prefixes": ["c:/windows", "/etc"],
    "blocked_shell_pattern": r"(rm\s+-rf\s+/|shutdown)",
}


def test_classify_tool_call_preserves_safe_and_approval_policy():
    assert classify_tool_call("git_diff", {}, POLICY) == "safe"
    assert classify_tool_call("run_tests", {}, POLICY) == "safe"
    assert classify_tool_call("file_write", {"path": "C:/toneclaw/out.txt"}, POLICY) == "needs_approval"
    assert classify_tool_call("apply_patch", {"patch": "diff --git a/a b/a"}, POLICY) == "needs_approval"


def test_classify_tool_call_blocks_sensitive_paths_and_commands():
    assert classify_tool_call("file_read", {"path": "C:/Windows/System32/hosts"}, POLICY) == "blocked"
    assert classify_tool_call("file_write", {"path": "/etc/passwd"}, POLICY) == "blocked"
    assert classify_tool_call("shell", {"command": "rm -rf /"}, POLICY) == "blocked"
    assert classify_tool_call("shell", {"command": ""}, POLICY) == "blocked"


def test_classify_tool_call_blocks_unknown_tools():
    assert classify_tool_call("unknown_tool", {}, POLICY) == "blocked"


def test_load_policy_falls_back_closed_for_missing_file():
    assert load_policy("C:/toneclaw/does-not-exist/tool-schemas.json") == {}


def test_tool_schema_policy_matches_expected_backend_classification():
    schema_path = ROOT / "agent" / "tool-schemas.json"
    policy = json.loads(schema_path.read_text(encoding="utf-8"))["policy"]

    for tool_name in policy["safe"]:
        params = {"path": "C:/toneclaw/README.md"} if tool_name == "file_read" else {}
        assert classify_tool_call(tool_name, params, policy) == "safe"

    for tool_name in policy["needs_approval"]:
        params = {"command": "dir"} if tool_name == "shell" else {"path": "C:/toneclaw/out.txt", "patch": "diff"}
        assert classify_tool_call(tool_name, params, policy) == "needs_approval"

    assert classify_tool_call("shell", {"command": "shutdown /s"}, policy) == "blocked"
    assert classify_tool_call("file_read", {"path": "C:/Windows/System32/drivers/etc/hosts"}, policy) == "blocked"


def test_steering_read_only_blocks_write_tools():
    picoclaw.reset_steering_state()
    picoclaw.apply_steering_message({"type": "steering", "action": "read_only"})
    policy = {"needs_approval": ["file_write", "shell"], "safe": ["file_read"]}

    assert picoclaw._classify_tool_call("file_write", {"path": "C:/toneclaw/a.txt"}, policy) == "blocked"
    assert picoclaw._classify_tool_call("file_read", {"path": "C:/toneclaw/a.txt"}, policy) == "safe"
    picoclaw.reset_steering_state()


def test_steering_no_shell_blocks_shell_only():
    picoclaw.reset_steering_state()
    result = picoclaw.apply_steering_message({"type": "steering", "action": "no_shell"})
    policy = {"needs_approval": ["file_write", "shell"], "safe": ["file_read"]}

    assert result["handled"] is True
    assert picoclaw._classify_tool_call("shell", {"command": "echo ok"}, policy) == "blocked"
    assert picoclaw._classify_tool_call("file_write", {"path": "C:/toneclaw/a.txt"}, policy) == "needs_approval"
    picoclaw.reset_steering_state()


def test_web_search_normalizes_searxng_results(monkeypatch):
    payload = {
        "results": [
            {
                "title": "ToneClaw result",
                "url": "https://example.com/toneclaw",
                "content": "Search snippet",
                "engine": "duckduckgo",
                "score": 1.0,
            }
        ],
        "suggestions": ["toneclaw docs"],
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, *_args):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(picoclaw.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())

    result = picoclaw.cmd_web_search("toneclaw", max_results=3)

    assert result["provider"] == "searxng"
    assert result["result_count"] == 1
    assert result["results"][0]["title"] == "ToneClaw result"
    assert result["results"][0]["url"] == "https://example.com/toneclaw"


def test_web_fetch_blocks_local_targets():
    result = picoclaw.cmd_web_fetch("http://localhost:8080")

    assert "error" in result
    assert "Local" in result["error"]


def test_chat_ollama_once_sends_num_ctx_by_default_and_allows_override(monkeypatch):
    """Regression test: Ollama/llama.cpp defaults to a 4096-token context when a GGUF's
    Modelfile doesn't set one, which is too small once the system prompt + full tool-schema
    list is included (~5300 tokens observed for role=matue in manual testing). Every
    _chat_ollama_once call must set num_ctx so real GGUF pulls (e.g. via `ollama pull hf.co/...`)
    don't 400 with exceed_context_size_error.
    """
    captured_payloads = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, *_args):
            return json.dumps({"message": {"content": "ok", "tool_calls": []}}).encode("utf-8")

    def fake_urlopen(req, *_args, **_kwargs):
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr(picoclaw.urllib.request, "urlopen", fake_urlopen)

    picoclaw._chat_ollama_once(messages=[{"role": "user", "content": "hi"}], model="m", tool_schemas=[], timeout_seconds=5)
    assert captured_payloads[-1]["options"]["num_ctx"] == picoclaw.OLLAMA_NUM_CTX


def test_chat_ollama_once_sends_keep_alive(monkeypatch):
    """WP-29: keeps the resident model warm between matue<->specialist delegations instead of
    Ollama's own 5-minute default, since a 9-10GB GGUF reload measured ~10s in real testing."""
    captured_payloads = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, *_args):
            return json.dumps({"message": {"content": "ok", "tool_calls": []}}).encode("utf-8")

    def fake_urlopen(req, *_args, **_kwargs):
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr(picoclaw.urllib.request, "urlopen", fake_urlopen)

    picoclaw._chat_ollama_once(messages=[{"role": "user", "content": "hi"}], model="m", tool_schemas=[], timeout_seconds=5)
    assert captured_payloads[-1]["keep_alive"] == picoclaw.OLLAMA_KEEP_ALIVE

    picoclaw._chat_ollama_once(
        messages=[{"role": "user", "content": "hi"}], model="m", tool_schemas=[], timeout_seconds=5,
        options={"num_ctx": 32768},
    )
    assert captured_payloads[-1]["options"]["num_ctx"] == 32768
