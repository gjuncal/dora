import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from picoclaw_core.orchestration.skills import (
    load_skill,
    list_skill_drafts,
    list_skills,
    parse_legacy_prompt_skills,
    propose_skill_draft,
    promote_skill_draft,
    reject_skill_draft,
    select_skill_ids,
    select_skills,
    should_propose_skill,
)


def test_list_external_skills_from_repo():
    skills = list_skills("developer", ROOT / "agent" / "skills")
    ids = {skill.id for skill in skills}

    assert {"safe-refactor", "next-tauri-debug"}.issubset(ids)
    safe = next(skill for skill in skills if skill.id == "safe-refactor")
    assert safe.name == "Safe Refactor"
    assert safe.source == "external"
    assert "bounded code refactors" in safe.description


def test_load_skill_by_role_and_id():
    skill = load_skill("project-manager", "task-breakdown", ROOT / "agent" / "skills")

    assert skill is not None
    assert skill.name == "Task Breakdown"
    assert "Phases" in skill.content


def test_legacy_prompt_skill_fallback():
    content = """
Base prompt.

<!-- skill:legacy-one -->
## Legacy One
Legacy description.
**Tools:** file_read
<!-- /skill:legacy-one -->
"""
    skills = parse_legacy_prompt_skills(content, "developer")

    assert len(skills) == 1
    assert skills[0].id == "legacy-one"
    assert skills[0].source == "legacy_prompt"


def test_list_skills_includes_legacy_prompt_file():
    base = ROOT / "tmp" / f"skills_{uuid.uuid4().hex}"
    prompt = base / "developer.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text(
        """
<!-- skill:legacy-two -->
## Legacy Two
Legacy fallback.
<!-- /skill:legacy-two -->
""",
        encoding="utf-8",
    )

    skills = list_skills("developer", ROOT / "agent" / "skills", prompt)
    ids = {skill.id for skill in skills}

    assert "safe-refactor" in ids
    assert "legacy-two" in ids


def test_select_skill_ids_by_intent():
    assert select_skill_ids("developer", "Fix this Next Tauri sidecar bug") == [
        "next-tauri-debug",
        "safe-refactor",
    ]
    assert select_skill_ids("material-scientist", "Use RAG to compare polymer TG papers") == [
        "materials-literature-rag"
    ]
    assert select_skill_ids("project-manager", "Create a roadmap and risk breakdown") == ["task-breakdown"]


def test_select_skills_returns_existing_skill_objects():
    skills = select_skills("developer", "refactor this TypeScript component", ROOT / "agent" / "skills")

    assert [skill.id for skill in skills] == ["next-tauri-debug", "safe-refactor"]
    assert all(skill.content for skill in skills)


def test_should_propose_skill_only_when_no_existing_skill_matches():
    assert (
        should_propose_skill(
            "developer",
            "Criar workflow recorrente especializado para auditoria de releases e checklist de rollout",
            ROOT / "agent" / "skills",
        )
        is True
    )
    assert should_propose_skill("developer", "Fix this Next Tauri test", ROOT / "agent" / "skills") is False


def test_propose_skill_draft_creates_inactive_draft_and_deduplicates():
    base = ROOT / "tmp" / f"skill_draft_{uuid.uuid4().hex}"
    result = propose_skill_draft(
        "developer",
        "Release Audit",
        "Workflow recorrente para auditar release antes de publicar.",
        base,
        evidence="Solicitado durante planejamento.",
    )

    assert result["created"] is True
    assert result["active"] is False
    draft_path = pathlib.Path(result["path"])
    assert draft_path.exists()
    assert "_drafts" in draft_path.parts
    assert "Status: draft" in draft_path.read_text(encoding="utf-8")
    assert list_skills("developer", base) == []

    duplicate = propose_skill_draft(
        "developer",
        "Release Audit",
        "Workflow recorrente para auditar release antes de publicar.",
        base,
    )
    assert duplicate["created"] is False
    assert duplicate["status"] == "duplicate_draft"


def test_list_skills_ignores_drafts_directory():
    base = ROOT / "tmp" / f"skill_drafts_hidden_{uuid.uuid4().hex}"
    draft = base / "_drafts" / "developer" / "hidden-skill" / "SKILL.md"
    active = base / "developer" / "active-skill" / "SKILL.md"
    draft.parent.mkdir(parents=True)
    active.parent.mkdir(parents=True)
    draft.write_text("# Hidden Skill\n\n## When to use\n\nDraft only.", encoding="utf-8")
    active.write_text("# Active Skill\n\n## When to use\n\nActive only.", encoding="utf-8")

    skills = list_skills("developer", base)

    assert [skill.id for skill in skills] == ["active-skill"]


def test_propose_skill_draft_deduplicates_against_active_skill():
    base = ROOT / "tmp" / f"skill_draft_active_duplicate_{uuid.uuid4().hex}"
    active = base / "developer" / "release-audit" / "SKILL.md"
    active.parent.mkdir(parents=True)
    active.write_text("# Release Audit\n\n## When to use\n\nActive.", encoding="utf-8")

    result = propose_skill_draft(
        "developer",
        "Release Audit",
        "Workflow recorrente para auditar release antes de publicar.",
        base,
    )

    assert result["created"] is False
    assert result["status"] == "duplicate_active"
    assert not (base / "_drafts" / "developer" / "release-audit" / "SKILL.md").exists()


def test_list_skill_drafts_returns_only_drafts():
    base = ROOT / "tmp" / f"skill_drafts_list_{uuid.uuid4().hex}"
    propose_skill_draft("developer", "Release Audit", "Workflow recorrente para release.", base)

    drafts = list_skill_drafts("developer", base)

    assert [draft.id for draft in drafts] == ["release-audit"]
    assert drafts[0].source == "draft"
    assert list_skills("developer", base) == []


def test_promote_skill_draft_moves_draft_to_active():
    base = ROOT / "tmp" / f"skill_promote_{uuid.uuid4().hex}"
    propose_skill_draft("developer", "Release Audit", "Workflow recorrente para release.", base)

    result = promote_skill_draft("developer", "release-audit", base)

    assert result["promoted"] is True
    assert result["active"] is True
    assert (base / "developer" / "release-audit" / "SKILL.md").exists()
    assert list_skill_drafts("developer", base) == []
    assert [skill.id for skill in list_skills("developer", base)] == ["release-audit"]


def test_promote_skill_draft_does_not_overwrite_active_skill():
    base = ROOT / "tmp" / f"skill_promote_duplicate_{uuid.uuid4().hex}"
    active = base / "developer" / "release-audit" / "SKILL.md"
    draft = base / "_drafts" / "developer" / "release-audit" / "SKILL.md"
    active.parent.mkdir(parents=True)
    draft.parent.mkdir(parents=True)
    active.write_text("# Active\n\n## When to use\n\nActive.", encoding="utf-8")
    draft.write_text("# Draft\n\n## When to use\n\nDraft.", encoding="utf-8")

    result = promote_skill_draft("developer", "release-audit", base)

    assert result["promoted"] is False
    assert result["status"] == "duplicate_active"
    assert active.read_text(encoding="utf-8").startswith("# Active")
    assert draft.exists()


def test_reject_skill_draft_moves_draft_to_rejected():
    base = ROOT / "tmp" / f"skill_reject_{uuid.uuid4().hex}"
    propose_skill_draft("developer", "Release Audit", "Workflow recorrente para release.", base)

    result = reject_skill_draft("developer", "release-audit", base)

    assert result["rejected"] is True
    assert result["active"] is False
    assert pathlib.Path(result["path"]).exists()
    assert "_rejected" in pathlib.Path(result["path"]).parts
    assert list_skill_drafts("developer", base) == []
    assert list_skills("developer", base) == []
