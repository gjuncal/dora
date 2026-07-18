from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    role: str
    description: str
    path: str = ""
    source: str = "external"
    content: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "agentRole": self.role,
            "description": self.description,
            "path": self.path,
            "source": self.source,
        }


def _title_from_markdown(content: str, fallback: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip() or fallback
    return fallback


def _description_from_markdown(content: str) -> str:
    lines = [line.strip() for line in content.splitlines()]
    for idx, line in enumerate(lines):
        if line.lower() == "## when to use":
            desc = []
            for next_line in lines[idx + 1:]:
                if next_line.startswith("## "):
                    break
                if next_line:
                    desc.append(next_line)
            return " ".join(desc).strip()
    for line in lines:
        if line and not line.startswith("#"):
            return line
    return ""


def parse_legacy_prompt_skills(content: str, role: str) -> list[Skill]:
    skills: list[Skill] = []
    pattern = r"<!-- skill:([a-z0-9-]+) -->\s*\n## (.+)\n([\s\S]*?)<!-- /skill:\1 -->"
    for match in re.finditer(pattern, content):
        skill_id = match.group(1)
        name = match.group(2).strip()
        body = match.group(3).strip()
        skills.append(
            Skill(
                id=skill_id,
                name=name,
                role=role,
                description=body,
                source="legacy_prompt",
                content=body,
            )
        )
    return skills


def list_external_skills(skills_root: str | Path, role: str) -> list[Skill]:
    role_dir = Path(skills_root) / role
    if not role_dir.exists():
        return []
    skills: list[Skill] = []
    for skill_file in sorted(role_dir.glob("*/SKILL.md")):
        content = skill_file.read_text(encoding="utf-8")
        skill_id = skill_file.parent.name
        skills.append(
            Skill(
                id=skill_id,
                name=_title_from_markdown(content, skill_id),
                role=role,
                description=_description_from_markdown(content),
                path=str(skill_file),
                source="external",
                content=content,
            )
        )
    return skills


def list_skills(role: str, skills_root: str | Path, prompt_path: str | Path | None = None) -> list[Skill]:
    skills = list_external_skills(skills_root, role)
    if prompt_path:
        path = Path(prompt_path)
        if path.exists():
            skills.extend(parse_legacy_prompt_skills(path.read_text(encoding="utf-8"), role))
    return skills


def load_skill(role: str, skill_id: str, skills_root: str | Path, prompt_path: str | Path | None = None) -> Skill | None:
    for skill in list_skills(role, skills_root, prompt_path):
        if skill.id == skill_id:
            return skill
    return None


def select_skill_ids(role: str, message: str, *, max_skills: int = 2) -> list[str]:
    role = str(role or "").strip().lower()
    text = str(message or "").lower()
    selected: list[str] = []

    def add(skill_id: str) -> None:
        if skill_id not in selected and len(selected) < max_skills:
            selected.append(skill_id)

    if role == "developer":
        if any(term in text for term in ["next", "tauri", "sidecar", "use-chat", "component", "tsx", "vite", "vitest"]):
            add("next-tauri-debug")
        if any(term in text for term in ["refactor", "bug", "fix", "test", "patch", "implement", "code", "typescript", "python"]):
            add("safe-refactor")

    if role in {"material-scientist", "materials"}:
        if any(term in text for term in ["paper", "literature", "rag", "edx", "tg", "tga", "mev", "sem", "xrd", "ftir", "polymer"]):
            add("materials-literature-rag")

    if role == "project-manager":
        if any(term in text for term in ["roadmap", "status", "risk", "milestone", "phase", "ticket", "breakdown", "plan"]):
            add("task-breakdown")

    return selected


def select_skills(role: str, message: str, skills_root: str | Path, prompt_path: str | Path | None = None, *, max_skills: int = 2) -> list[Skill]:
    available = {skill.id: skill for skill in list_skills(role, skills_root, prompt_path)}
    return [
        available[skill_id]
        for skill_id in select_skill_ids(role, message, max_skills=max_skills)
        if skill_id in available
    ]


def slugify_skill_name(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return slug or "proposed-skill"


def should_propose_skill(role: str, message: str, skills_root: str | Path, prompt_path: str | Path | None = None) -> bool:
    if select_skills(role, message, skills_root, prompt_path):
        return False
    text = str(message or "").strip()
    if len(text) < 40:
        return False
    signals = [
        "sempre",
        "recorrente",
        "workflow",
        "processo",
        "especializado",
        "dominio",
        "domain",
        "repetir",
        "padrao",
        "checklist",
    ]
    return any(signal in text.lower() for signal in signals)


def propose_skill_draft(
    role: str,
    name: str,
    message: str,
    skills_root: str | Path,
    prompt_path: str | Path | None = None,
    *,
    evidence: str = "",
) -> dict[str, Any]:
    skill_id = slugify_skill_name(name)
    skills_root = Path(skills_root)

    if load_skill(role, skill_id, skills_root, prompt_path):
        return {"created": False, "status": "duplicate_active", "id": skill_id}

    draft_dir = skills_root / "_drafts" / role / skill_id
    draft_path = draft_dir / "SKILL.md"
    if draft_path.exists():
        return {
            "created": False,
            "status": "duplicate_draft",
            "id": skill_id,
            "path": str(draft_path),
        }

    draft_dir.mkdir(parents=True, exist_ok=True)
    evidence_text = str(evidence or message or "").strip()
    content = (
        f"# {str(name or skill_id).strip()}\n\n"
        "## When to use\n\n"
        f"Use when the user request matches this recurring capability gap: {str(message or '').strip()}\n\n"
        "## Expected inputs\n\n"
        "- User goal or recurring workflow description.\n"
        "- Relevant files, constraints, examples, or acceptance criteria.\n\n"
        "## Allowed tools\n\n"
        "- `file_read`\n"
        "- `git_diff`\n"
        "- `run_tests` with approval when needed\n"
        "- `apply_patch` with approval\n\n"
        "## Output format\n\n"
        "1. Scope understood.\n"
        "2. Proposed steps.\n"
        "3. Files or artifacts changed.\n"
        "4. Validation performed.\n"
        "5. Residual risks.\n\n"
        "## Origin\n\n"
        f"- Role: `{role}`\n"
        f"- Evidence: {evidence_text}\n"
        "- Status: draft, requires human approval before activation.\n"
    )
    draft_path.write_text(content, encoding="utf-8")
    return {
        "created": True,
        "status": "draft_created",
        "id": skill_id,
        "name": str(name or skill_id).strip(),
        "role": role,
        "path": str(draft_path),
        "active": False,
    }


def list_skill_drafts(role: str, skills_root: str | Path) -> list[Skill]:
    draft_role_dir = Path(skills_root) / "_drafts" / role
    if not draft_role_dir.exists():
        return []
    drafts: list[Skill] = []
    for skill_file in sorted(draft_role_dir.glob("*/SKILL.md")):
        content = skill_file.read_text(encoding="utf-8")
        if "Status: promoted" in content or "Status: rejected" in content:
            continue
        skill_id = skill_file.parent.name
        drafts.append(
            Skill(
                id=skill_id,
                name=_title_from_markdown(content, skill_id),
                role=role,
                description=_description_from_markdown(content),
                path=str(skill_file),
                source="draft",
                content=content,
            )
        )
    return drafts


def _retire_draft_file(path: Path, status: str) -> None:
    try:
        path.unlink()
    except OSError:
        try:
            path.write_text(f"# Retired Draft\n\n- Status: {status}\n", encoding="utf-8")
        except OSError:
            pass
    try:
        path.parent.rmdir()
        path.parent.parent.rmdir()
    except OSError:
        pass


def promote_skill_draft(
    role: str,
    skill_id: str,
    skills_root: str | Path,
    prompt_path: str | Path | None = None,
) -> dict[str, Any]:
    skill_id = slugify_skill_name(skill_id)
    skills_root = Path(skills_root)
    if load_skill(role, skill_id, skills_root, prompt_path):
        return {"promoted": False, "status": "duplicate_active", "id": skill_id}

    draft_dir = skills_root / "_drafts" / role / skill_id
    draft_path = draft_dir / "SKILL.md"
    if not draft_path.exists():
        return {"promoted": False, "status": "missing_draft", "id": skill_id}

    active_dir = skills_root / role / skill_id
    active_path = active_dir / "SKILL.md"
    if active_path.exists():
        return {"promoted": False, "status": "duplicate_active", "id": skill_id, "path": str(active_path)}

    active_dir.mkdir(parents=True, exist_ok=True)
    active_path.write_text(draft_path.read_text(encoding="utf-8"), encoding="utf-8")
    _retire_draft_file(draft_path, "promoted")
    return {
        "promoted": True,
        "status": "promoted",
        "id": skill_id,
        "role": role,
        "path": str(active_path),
        "active": True,
    }


def reject_skill_draft(role: str, skill_id: str, skills_root: str | Path) -> dict[str, Any]:
    skill_id = slugify_skill_name(skill_id)
    skills_root = Path(skills_root)
    draft_dir = skills_root / "_drafts" / role / skill_id
    draft_path = draft_dir / "SKILL.md"
    if not draft_path.exists():
        return {"rejected": False, "status": "missing_draft", "id": skill_id}

    rejected_root = skills_root / "_rejected" / role
    rejected_dir = rejected_root / skill_id
    suffix = 1
    while rejected_dir.exists():
        suffix += 1
        rejected_dir = rejected_root / f"{skill_id}-{suffix}"

    rejected_dir.mkdir(parents=True, exist_ok=True)
    rejected_path = rejected_dir / "SKILL.md"
    rejected_path.write_text(draft_path.read_text(encoding="utf-8"), encoding="utf-8")
    _retire_draft_file(draft_path, "rejected")
    return {
        "rejected": True,
        "status": "rejected",
        "id": skill_id,
        "role": role,
        "path": str(rejected_path),
        "active": False,
    }
