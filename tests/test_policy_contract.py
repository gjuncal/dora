import json
import pathlib
import sys

import pytest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.safety.policy import (  # type: ignore  # noqa: E402
    classify_tool_call,
    load_permission_profiles,
    load_policy,
    load_tool_risk,
    resolve_tool_decision,
)
import picoclaw  # type: ignore  # noqa: E402


def _policy() -> dict:
    return load_policy(str(ROOT / "agent" / "tool-schemas.json"))


def _profiles() -> dict:
    return load_permission_profiles(str(ROOT / "agent" / "permission-profiles.json"))


def _profiles_raw() -> dict:
    return json.loads((ROOT / "agent" / "permission-profiles.json").read_text(encoding="utf-8"))


def test_backend_policy_classifies_safe_approval_blocked_and_unknown():
    policy = _policy()

    assert classify_tool_call("file_read", {"path": "C:/toneclaw/README.md"}, policy) == "safe"
    assert classify_tool_call("git_diff", {}, policy) == "safe"
    assert classify_tool_call("file_write", {"path": "C:/toneclaw/out.txt"}, policy) == "needs_approval"
    assert classify_tool_call("apply_patch", {"patch": "diff --git a/a b/a"}, policy) == "needs_approval"
    assert classify_tool_call("unknown_tool", {}, policy) == "blocked"


def test_backend_policy_blocks_sensitive_paths_and_destructive_shell():
    policy = _policy()

    assert classify_tool_call("file_read", {"path": "C:/Windows/System32/drivers/etc/hosts"}, policy) == "blocked"
    assert classify_tool_call("file_write", {"path": "C:/Windows/System32/demo.txt"}, policy) == "blocked"
    assert classify_tool_call("shell", {"command": "rm -rf /"}, policy) == "blocked"
    assert classify_tool_call("shell", {"command": "echo ok"}, policy) == "needs_approval"


def test_direct_shell_command_keeps_runtime_safety_guards():
    destructive = picoclaw.cmd_shell("rm -rf /")
    assert "error" in destructive
    assert "blocked" in destructive["error"].lower()

    too_long = picoclaw.cmd_shell("python --version", timeout=picoclaw._MAX_SHELL_TIMEOUT + 1)
    assert too_long["error"].startswith("Timeout exceeds max allowed")

    outside_cwd = picoclaw.cmd_shell("python --version", cwd="C:/Windows")
    assert "outside allowlist" in outside_cwd["error"]


def test_write_path_stays_inside_allowed_roots(monkeypatch):
    allowed = ROOT / "tmp" / "policy_write_allowed"
    allowed.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(picoclaw, "_ALLOWED_PATH_ROOTS", [str(allowed)])

    accepted = picoclaw.cmd_file_write(str(allowed / "ok.txt"), "ok")
    assert accepted["written"] is True

    denied = picoclaw.cmd_file_write(str(ROOT / "blocked.txt"), "no")
    assert "outside allowlist" in denied["error"]


def test_tool_schema_lists_policy_tools_consistently():
    schema = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))
    tool_names = {tool["function"]["name"] for tool in schema["tools"]}
    policy_tools = set(schema["policy"]["safe"]) | set(schema["policy"]["needs_approval"])

    assert policy_tools.issubset(tool_names)


def test_steering_read_only_and_no_shell_block_sensitive_runtime_tools():
    policy = _policy()
    picoclaw.reset_steering_state()

    picoclaw.apply_steering_message({"type": "steering", "action": "read_only"})
    assert picoclaw._classify_tool_call("file_write", {"path": "C:/toneclaw/out.txt"}, policy) == "blocked"
    assert picoclaw._classify_tool_call("apply_patch", {"patch": "diff --git a/a b/a"}, policy) == "blocked"
    assert picoclaw._classify_tool_call("file_read", {"path": "C:/toneclaw/README.md"}, policy) == "safe"

    picoclaw.reset_steering_state()
    picoclaw.apply_steering_message({"type": "steering", "action": "no_shell"})
    assert picoclaw._classify_tool_call("shell", {"command": "echo ok"}, policy) == "blocked"

    picoclaw.reset_steering_state()


# ── WP-06: risk categories + permission profiles ──────────────────────────

def test_every_policy_tool_has_a_risk_classification():
    schema = json.loads((ROOT / "agent" / "tool-schemas.json").read_text(encoding="utf-8"))
    policy_tools = set(schema["policy"]["safe"]) | set(schema["policy"]["needs_approval"])
    risk_map = load_tool_risk(schema["policy"])
    valid_categories = set(_profiles_raw()["risk_categories"])

    assert policy_tools.issubset(risk_map.keys())
    for tool_name, risk in risk_map.items():
        assert risk["category"] in valid_categories, f"{tool_name} has unknown risk category {risk['category']!r}"
        assert isinstance(risk["reversible"], bool)
        assert risk["scope_type"] in {"path", "domain", "none"}


def test_every_profile_defines_a_rule_for_every_risk_category():
    raw = _profiles_raw()
    categories = set(raw["risk_categories"])
    for profile_name, rules in raw["profiles"].items():
        assert set(rules.keys()) == categories, f"profile {profile_name!r} has mismatched categories"
        for category, rule in rules.items():
            assert rule in {"allow", "ask", "deny"}, f"{profile_name}.{category} has invalid rule {rule!r}"


def test_resolve_tool_decision_matches_classify_tool_call_without_profile():
    policy = _policy()
    for name, args in (
        ("file_read", {"path": "C:/toneclaw/README.md"}),
        ("file_write", {"path": "C:/toneclaw/out.txt"}),
        ("shell", {"command": "echo ok"}),
        ("unknown_tool", {}),
    ):
        assert resolve_tool_decision(name, args, policy) == classify_tool_call(name, args, policy)
        assert resolve_tool_decision(name, args, policy, profile=None) == classify_tool_call(name, args, policy)


def test_read_only_profile_blocks_writes_and_shell_but_allows_reads():
    policy = _policy()
    profiles = _profiles()

    assert resolve_tool_decision("file_write", {"path": "C:/toneclaw/out.txt"}, policy, "read_only", profiles) == "blocked"
    assert resolve_tool_decision("shell", {"command": "echo ok"}, policy, "read_only", profiles) == "blocked"
    assert resolve_tool_decision("web_search", {"query": "x"}, policy, "read_only", profiles) == "blocked"
    assert resolve_tool_decision("file_read", {"path": "C:/toneclaw/README.md"}, policy, "read_only", profiles) == "safe"
    assert resolve_tool_decision("git_diff", {}, policy, "read_only", profiles) == "safe"


def test_research_profile_allows_network_but_denies_writes_and_shell():
    policy = _policy()
    profiles = _profiles()

    assert resolve_tool_decision("web_search", {"query": "PFOA"}, policy, "research", profiles) == "safe"
    assert resolve_tool_decision("file_write", {"path": "C:/toneclaw/out.txt"}, policy, "research", profiles) == "blocked"
    assert resolve_tool_decision("shell", {"command": "echo ok"}, policy, "research", profiles) == "blocked"


def test_dev_and_admin_profiles_keep_writes_and_shell_at_needs_approval():
    policy = _policy()
    profiles = _profiles()

    for profile in ("dev", "admin"):
        assert resolve_tool_decision("file_write", {"path": "C:/toneclaw/out.txt"}, policy, profile, profiles) == "needs_approval"
        assert resolve_tool_decision("shell", {"command": "echo ok"}, policy, profile, profiles) == "needs_approval"
        assert resolve_tool_decision("web_search", {"query": "x"}, policy, profile, profiles) == "safe"
        assert resolve_tool_decision("file_read", {"path": "C:/toneclaw/README.md"}, policy, profile, profiles) == "safe"


def test_credentials_always_blocked_and_destructive_always_needs_approval_even_in_admin():
    # No shipped tool carries these categories yet (WP-09/WP-13 will add them);
    # synthesize one so the hard-override invariant is tested regardless.
    policy = dict(_policy())
    policy["safe"] = list(policy["safe"]) + ["fake_credentials_tool"]
    policy["needs_approval"] = list(policy["needs_approval"]) + ["fake_destructive_tool"]
    policy["risk"] = dict(policy["risk"])
    policy["risk"]["fake_credentials_tool"] = {"category": "credentials", "reversible": False, "scope_type": "none"}
    policy["risk"]["fake_destructive_tool"] = {"category": "destructive", "reversible": False, "scope_type": "none"}
    profiles = _profiles()

    for profile in ("read_only", "research", "dev", "admin"):
        assert resolve_tool_decision("fake_credentials_tool", {}, policy, profile, profiles) == "blocked"
        assert resolve_tool_decision("fake_destructive_tool", {}, policy, profile, profiles) == "needs_approval"


def test_permission_profile_matrix_matches_profiles_json():
    policy = _policy()
    profiles = _profiles()
    risk_map = load_tool_risk(policy)
    raw = _profiles_raw()

    # Pick one representative tool per risk category present among the 15 shipped tools.
    representative_tool = {}
    for name, risk in risk_map.items():
        representative_tool.setdefault(risk["category"], name)

    sample_args = {
        "file_write": {"path": "C:/toneclaw/out.txt"},
        "shell": {"command": "echo ok"},
    }

    for profile_name, rules in raw["profiles"].items():
        for category, rule in rules.items():
            tool_name = representative_tool.get(category)
            if tool_name is None:
                continue  # no shipped tool uses this category (e.g. destructive/email_send/browser/credentials/remote)
            decision = resolve_tool_decision(tool_name, sample_args.get(tool_name, {}), policy, profile_name, profiles)
            if rule == "deny":
                assert decision == "blocked", f"{profile_name}.{category} ({tool_name}) expected blocked, got {decision}"
            elif rule == "ask":
                assert decision == "needs_approval", f"{profile_name}.{category} ({tool_name}) expected needs_approval, got {decision}"
            else:  # allow -> keeps whatever classify_tool_call already said (safe or needs_approval)
                assert decision in ("safe", "needs_approval"), f"{profile_name}.{category} ({tool_name}) unexpectedly blocked"


def test_cli_policy_profiles_and_classify_subcommands(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["picoclaw", "policy", "profiles"])
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    assert exc_info.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert "profiles" in out
    assert "read_only" in out["profiles"]

    monkeypatch.setattr(
        sys, "argv",
        ["picoclaw", "policy", "classify", "--tool", "file_write",
         "--args-json", '{"path": "C:/toneclaw/out.txt"}', "--profile", "read_only"],
    )
    with pytest.raises(SystemExit) as exc_info:
        picoclaw.main()
    assert exc_info.value.code == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"tool": "file_write", "profile": "read_only", "decision": "blocked"}
