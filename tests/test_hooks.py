import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.orchestration.hooks import HOOK_NAMES, HookManager, create_default_hook_manager
import picoclaw  # type: ignore  # noqa: E402


def test_hook_manager_registers_and_runs_hooks_in_order():
    manager = HookManager()

    manager.register("before_llm", lambda ctx: {"trace": ctx.get("trace", []) + ["a"]})
    manager.register("before_llm", lambda ctx: {"trace": ctx.get("trace", []) + ["b"], "model": "local"})

    result = manager.run("before_llm", {"trace": []})

    assert result["trace"] == ["a", "b"]
    assert result["model"] == "local"


def test_hook_manager_catches_hook_errors_as_warnings():
    manager = HookManager()

    def broken(_ctx):
        raise RuntimeError("boom")

    manager.register("after_tool", broken)
    manager.register("after_tool", lambda ctx: {"ok": True})

    result = manager.run("after_tool", {"tool": "shell"})

    assert result["ok"] is True
    assert len(manager.warnings) == 1
    assert manager.warnings[0].hook == "after_tool"
    assert "boom" in manager.warnings[0].error


def test_hook_manager_rejects_unknown_hooks():
    manager = create_default_hook_manager()

    with pytest.raises(ValueError, match="Unknown hook"):
        manager.register("not_a_hook", lambda ctx: ctx)

    assert "before_llm" in HOOK_NAMES
    assert "on_budget_exceeded" in HOOK_NAMES


def test_picoclaw_tool_hooks_run_around_safe_tool(monkeypatch):
    manager = HookManager()
    seen: list[tuple[str, str]] = []
    manager.register("before_tool", lambda ctx: seen.append(("before", str(ctx["tool"]))) or None)
    manager.register("after_tool", lambda ctx: seen.append(("after", str(ctx["tool"]))) or None)

    monkeypatch.setattr(picoclaw, "HOOK_MANAGER", manager)
    monkeypatch.setattr(picoclaw, "_load_policy", lambda: {"safe": ["file_read"]})
    monkeypatch.setattr(picoclaw, "_dispatch_tool", lambda name, args, role: {"content": "ok"})
    monkeypatch.setattr(picoclaw, "emit_event", lambda *_args, **_kwargs: None)

    result = picoclaw.execute_tool_call("file_read", {"path": "C:/toneclaw/a.txt"}, "developer")

    assert result["success"] is True
    assert seen == [("before", "file_read"), ("after", "file_read")]


def test_picoclaw_cloud_hooks_run_on_success(monkeypatch):
    manager = HookManager()
    seen: list[tuple[str, str]] = []
    manager.register("before_llm", lambda ctx: seen.append(("before", str(ctx["provider"]))) or None)
    manager.register("after_llm", lambda ctx: seen.append(("after", str(ctx["provider"]))) or None)

    monkeypatch.setattr(picoclaw, "HOOK_MANAGER", manager)
    monkeypatch.setattr(picoclaw, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(picoclaw, "MAX_MODE_PROVIDER_ORDER", ["openrouter"])
    monkeypatch.setattr(picoclaw, "_call_openrouter", lambda *_args, **_kwargs: "cloud ok")

    result = picoclaw._call_cloud_max_provider([{"role": "user", "content": "hi"}])

    assert result["response"] == "cloud ok"
    assert seen == [("before", "cloud"), ("after", "openrouter")]
