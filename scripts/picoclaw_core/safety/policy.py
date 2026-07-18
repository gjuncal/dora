from __future__ import annotations

import json
import re


def load_policy(schemas_path: str) -> dict:
    try:
        with open(schemas_path, "r", encoding="utf-8") as f:
            return json.load(f).get("policy", {})
    except Exception:
        return {}


def classify_tool_call(name: str, args: dict, policy: dict) -> str:
    safe = set(policy.get("safe", []))
    needs_approval = set(policy.get("needs_approval", []))
    blocked_prefixes = [p.lower() for p in policy.get("blocked_path_prefixes", [])]
    blocked_shell_raw = policy.get("blocked_shell_pattern", "")

    if name in safe:
        if name in ("file_read", "data_read", "data_stats", "fs_scan", "fs_plan", "repo_search", "pdf_extract"):
            path = str(args.get("path", args.get("root", ""))).replace("\\", "/").lower()
            for prefix in blocked_prefixes:
                if path.startswith(prefix):
                    return "blocked"
        if name == "doc_compare":
            for key in ("path_a", "path_b"):
                path = str(args.get(key, "")).replace("\\", "/").lower()
                for prefix in blocked_prefixes:
                    if path.startswith(prefix):
                        return "blocked"
        return "safe"

    if name in needs_approval:
        if name == "shell":
            command = str(args.get("command", "")).strip()
            if not command:
                return "blocked"
            if blocked_shell_raw and re.search(blocked_shell_raw, command, re.IGNORECASE):
                return "blocked"
        if name in ("file_write", "excel_create", "word_create", "excel_edit", "word_edit"):
            path = str(args.get("path", "")).replace("\\", "/").lower()
            for prefix in blocked_prefixes:
                if path.startswith(prefix):
                    return "blocked"
        if name == "data_plot":
            path = str(args.get("out_path", "")).replace("\\", "/").lower()
            for prefix in blocked_prefixes:
                if path.startswith(prefix):
                    return "blocked"
        return "needs_approval"

    return "blocked"


# ── WP-06: risk categories + permission profiles ──────────────────────────
# Additive layer on top of classify_tool_call(). classify_tool_call() itself is
# untouched so existing callers/tests keep their exact current behavior.

ALWAYS_HARD_DENY_CATEGORIES = {"credentials"}
ALWAYS_NEEDS_APPROVAL_CATEGORIES = {"destructive"}


def load_tool_risk(policy: dict) -> dict:
    """Return {tool_name: {"category": ..., "reversible": ..., "scope_type": ...}}."""
    return policy.get("risk", {})


def load_permission_profiles(profiles_path: str) -> dict:
    """Load agent/permission-profiles.json's {profile_name: {category: allow|ask|deny}} map."""
    try:
        with open(profiles_path, "r", encoding="utf-8") as f:
            return json.load(f).get("profiles", {})
    except Exception:
        return {}


def resolve_tool_decision(
    name: str,
    args: dict,
    policy: dict,
    profile: str | None = None,
    profiles: dict | None = None,
) -> str:
    """Resolve safe/needs_approval/blocked, optionally narrowed by a permission profile.

    Backward compatible: with profile=None this returns exactly what classify_tool_call
    returns. A profile can only narrow the decision (safe/needs_approval -> needs_approval
    or blocked), never widen it past what classify_tool_call already allows.
    """
    base = classify_tool_call(name, args, policy)
    if base == "blocked" or not profile:
        return base

    risk = load_tool_risk(policy).get(name, {})
    category = risk.get("category")
    if category is None:
        return base

    if category in ALWAYS_HARD_DENY_CATEGORIES:
        return "blocked"
    if category in ALWAYS_NEEDS_APPROVAL_CATEGORIES:
        return "needs_approval"

    rule = (profiles or {}).get(profile, {}).get(category)
    if rule == "deny":
        return "blocked"
    if rule == "ask":
        return "needs_approval"
    return base

