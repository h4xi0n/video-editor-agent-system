"""Validation tests for Antigravity slash-command skills and plugin manifest."""

import json
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_frontmatter(skill_path: Path) -> dict:
    text = skill_path.read_text(encoding="utf-8")
    assert text.startswith("---"), f"{skill_path} must start with YAML frontmatter"
    parts = text.split("---", 2)
    assert len(parts) >= 3, f"{skill_path} must have closing --- frontmatter delimiter"
    data = yaml.safe_load(parts[1])
    assert isinstance(data, dict), f"{skill_path} frontmatter must parse to a mapping"
    return data


@pytest.mark.parametrize(
    ("rel_path", "expected_name"),
    [
        (".agents/skills/veas/SKILL.md", "veas"),
        (".agents/skills/veas-lite/SKILL.md", "veas-lite"),
        ("skills/veas/SKILL.md", "veas"),
        ("skills/veas-lite/SKILL.md", "veas-lite"),
    ],
)
def test_skill_frontmatter_valid(rel_path: str, expected_name: str) -> None:
    skill_path = REPO_ROOT / rel_path
    assert skill_path.is_file(), f"Missing skill file: {skill_path}"
    meta = _parse_frontmatter(skill_path)
    assert meta.get("name") == expected_name
    assert isinstance(meta.get("description"), str) and meta["description"].strip()
    assert meta.get("disable-model-invocation") is True


def test_plugin_manifest_valid() -> None:
    manifest_path = REPO_ROOT / "plugin.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data.get("name") == "video-editor-agent-system"
    assert isinstance(data.get("version"), str) and data["version"].strip()
    assert isinstance(data.get("suggestedPrompts"), list)
    assert any(p.startswith("/veas ") for p in data["suggestedPrompts"])
    assert any(p.startswith("/veas-lite ") for p in data["suggestedPrompts"])


def test_veas03_specialist_skills_updated():
    """VEAS-03 #11: veas-transitions, veas-soundengineer, and veas-qc-auditor document new VEAS-03 features."""
    checks = {
        "skills/veas-transitions/SKILL.md": ("veas-transitions", ["flare_leak", "--sfx", "--sfx-preset"]),
        "skills/veas-soundengineer/SKILL.md": ("veas-soundengineer", ["fetch-sfx", "normalize=0", "a_sfx_mix"]),
        "skills/veas-qc-auditor/SKILL.md": ("veas-qc-auditor", ["TRANSITION_AUDIO", "40.0"]),
    }
    for rel_path, (expected_name, keywords) in checks.items():
        skill_path = REPO_ROOT / rel_path
        meta = _parse_frontmatter(skill_path)
        assert meta.get("name") == expected_name
        assert meta.get("disable-model-invocation") is True
        body = skill_path.read_text(encoding="utf-8")
        for kw in keywords:
            assert kw in body, f"Expected '{kw}' in {rel_path}"
