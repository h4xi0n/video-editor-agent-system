"""Unit tests for VEAS Phase 1 plugin & zero-clone distribution (VEAS-08)."""

from __future__ import annotations

import json
import os
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

import veas
from veas.cli.main import _resolve_local_skill_dirs, cli
from veas.core import plugin_assets
from veas.core.doctor import run_doctor
from veas.core.plugin_installer import (
    IDE_TARGETS,
    PLUGIN_VERSION_FILE,
    resolve_target_dir,
)
from veas.models.distribution import DoctorReport

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate Path.home() across POSIX and Windows."""
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    return home_dir


def test_metadata_and_plugin_json_parity() -> None:
    """Test #1: plugin.json Antigravity schema & version parity with veas and pyproject.toml."""
    plugin_data = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
    pyproject_data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert plugin_data["version"] == "1.4.0"
    assert veas.__version__ == "1.4.0"
    assert pyproject_data["project"]["version"] == "1.4.0"
    assert "license" not in plugin_data
    assert plugin_data["displayName"] == "Video Editor Agent System (VEAS)"
    assert plugin_data["logo"] == "assets/logo.svg"
    assert (REPO_ROOT / plugin_data["logo"]).is_file()
    assert isinstance(plugin_data["suggestedPrompts"], list)
    assert 1 <= len(plugin_data["suggestedPrompts"]) <= 3


def test_agents_rule_and_logo_svg() -> None:
    """Test #2: rules/AGENTS.md is plain markdown without frontmatter and assets/logo.svg is valid SVG."""
    rule_text = (REPO_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert not rule_text.lstrip().startswith("---")
    assert "veas" in rule_text
    assert "veas-lite" in rule_text
    assert "veas init" in rule_text

    svg_text = (REPO_ROOT / "assets" / "logo.svg").read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)
    assert root.tag.endswith("svg")


def test_plugin_assets_enumeration_and_simulated_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test #3: Enumerate & read bundled assets via repo fallback and simulated wheel ide_assets/."""
    assets = plugin_assets.list_bundled_assets()
    assert "plugin.json" in assets
    assert "assets/logo.svg" in assets
    assert "rules/AGENTS.md" in assets
    assert any(p.startswith("skills/") for p in assets)
    assert any(p.startswith(".claude-plugin/") for p in assets)
    assert any(p.startswith(".cursor/") for p in assets)
    assert any(p.startswith(".agents/") for p in assets)
    assert not any(p.startswith(".veas/") or p.startswith(".venv/") for p in assets)

    loaded_plugin = json.loads(plugin_assets.read_bundled_asset_text("plugin.json"))
    assert loaded_plugin["version"] == "1.4.0"

    # Simulated wheel layout where veas/ide_assets exists via importlib.resources
    fake_pkg = tmp_path / "site_pkg" / "veas"
    ide_assets = fake_pkg / "ide_assets"
    (ide_assets / "skills" / "veas").mkdir(parents=True)
    (ide_assets / "skills" / "veas" / "SKILL.md").write_text("# veas", encoding="utf-8")
    (ide_assets / "rules").mkdir(parents=True)
    (ide_assets / "rules" / "AGENTS.md").write_text("# rule", encoding="utf-8")
    (ide_assets / "assets").mkdir(parents=True)
    (ide_assets / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
    (ide_assets / "plugin.json").write_text('{"version":"1.4.0"}', encoding="utf-8")

    monkeypatch.setattr(plugin_assets.importlib_resources, "files", lambda _pkg: fake_pkg)
    assert plugin_assets.get_assets_root() == ide_assets
    assert "skills/veas/SKILL.md" in plugin_assets.list_bundled_assets("skills")


def test_doctor_binaries_and_json(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test #4: veas doctor --json reports binaries, OS-specific hints, and installed_extras."""
    runner = CliRunner()

    # Present binaries
    with (
        patch("shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
        patch(
            "importlib.util.find_spec",
            side_effect=lambda mod: object() if mod == "moderngl" else None,
        ),
    ):
        res_ok = runner.invoke(cli, ["doctor", "--json"])
    assert res_ok.exit_code == 0, res_ok.output
    report_ok = DoctorReport.model_validate_json(res_ok.output)
    assert report_ok.healthy is True
    assert report_ok.ffmpeg_ok is True
    assert report_ok.ffprobe_ok is True
    assert report_ok.install_hints == []
    assert report_ok.installed_extras["gpu"] is True
    assert report_ok.installed_extras["ai"] is False

    # Missing binaries across platforms
    for plat, expected_hint in [
        ("win32", "winget install Gyan.FFmpeg"),
        ("darwin", "brew install ffmpeg"),
        ("linux", "sudo apt install ffmpeg"),
    ]:
        monkeypatch.setattr("veas.core.doctor.sys.platform", plat)
        with patch("shutil.which", return_value=None):
            res_missing = runner.invoke(cli, ["doctor", "--json"])
        assert res_missing.exit_code == 0
        report_missing = DoctorReport.model_validate_json(res_missing.output)
        assert report_missing.healthy is False
        assert any(expected_hint in h for h in report_missing.install_hints)


def test_doctor_skew_detection(isolated_home: Path) -> None:
    """Test #5: DoctorReport.ide_targets detects missing, valid, skewed, and corrupted version stamps."""
    ag_dir = resolve_target_dir("antigravity", home=isolated_home)
    ag_dir.mkdir(parents=True)
    (ag_dir / PLUGIN_VERSION_FILE).write_text("1.4.0\n", encoding="utf-8")

    cursor_dir = resolve_target_dir("cursor", home=isolated_home)
    cursor_dir.mkdir(parents=True)
    (cursor_dir / PLUGIN_VERSION_FILE).write_text("0.9.0\n", encoding="utf-8")

    claude_dir = resolve_target_dir("claude", home=isolated_home)
    claude_dir.mkdir(parents=True)
    (claude_dir / PLUGIN_VERSION_FILE).write_text("   \n", encoding="utf-8")

    report = run_doctor(home=isolated_home)
    by_target = {item.target: item for item in report.ide_targets}

    assert by_target["antigravity"].installed is True
    assert by_target["antigravity"].version_skew is False
    assert by_target["antigravity"].plugin_version == "1.4.0"

    assert by_target["cursor"].installed is True
    assert by_target["cursor"].version_skew is True
    assert by_target["cursor"].plugin_version == "0.9.0"

    assert by_target["claude"].installed is True
    assert by_target["claude"].version_skew is True
    assert by_target["claude"].plugin_version == "unknown"

    assert by_target["codex"].installed is False


@pytest.mark.parametrize("target", IDE_TARGETS)
def test_plugin_install_targets_and_no_config_mutation(isolated_home: Path, target: str) -> None:
    """Test #6: veas plugin install copies files idempotently without symlinks or config.json edits."""
    config_file = isolated_home / ".gemini" / "config" / "config.json"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    original_config = '{"plugins": {"other-plugin": {"enabled": true}}}\n'
    config_file.write_text(original_config, encoding="utf-8")

    runner = CliRunner()
    res1 = runner.invoke(cli, ["plugin", "install", "--target", target])
    assert res1.exit_code == 0, res1.output

    target_dir = resolve_target_dir(target, home=isolated_home)  # type: ignore[arg-type]
    assert target_dir.is_dir()
    assert not target_dir.is_symlink()
    assert (target_dir / PLUGIN_VERSION_FILE).read_text(encoding="utf-8").strip() == "1.4.0"
    if target == "antigravity":
        assert (target_dir / "plugin.json").is_file()
        assert (target_dir / "assets" / "logo.svg").is_file()
        assert (target_dir / "rules" / "AGENTS.md").is_file()
    else:
        assert (target_dir / "veas" / "SKILL.md").is_file()

    # Idempotent second install
    res2 = runner.invoke(cli, ["plugin", "install", "--target", target])
    assert res2.exit_code == 0, res2.output

    # Never mutates ~/.gemini/config/config.json
    assert config_file.read_text(encoding="utf-8") == original_config


def test_plugin_install_force_and_symlink_guard(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test #7: Refuses to overwrite unmanaged directory or symlink/junction unless --force is passed."""
    runner = CliRunner()
    ag_dir = resolve_target_dir("antigravity", home=isolated_home)
    ag_dir.mkdir(parents=True)
    (ag_dir / "custom.txt").write_text("user data", encoding="utf-8")

    res_blocked = runner.invoke(cli, ["plugin", "install", "--target", "antigravity"])
    assert res_blocked.exit_code != 0
    assert "--force" in res_blocked.output

    res_forced = runner.invoke(cli, ["plugin", "install", "--target", "antigravity", "--force"])
    assert res_forced.exit_code == 0, res_forced.output
    assert (ag_dir / PLUGIN_VERSION_FILE).is_file()

    # Symlink guard on cursor skills dir
    cursor_dir = resolve_target_dir("cursor", home=isolated_home)
    dummy_src = tmp_path / "dummy_src"
    dummy_src.mkdir()
    symlink_target = cursor_dir / "veas"
    cursor_dir.mkdir(parents=True, exist_ok=True)
    created_real_symlink = False
    try:
        os.symlink(dummy_src, symlink_target, target_is_directory=True)
        created_real_symlink = True
    except OSError:
        symlink_target.mkdir()
        monkeypatch.setattr(
            "veas.core.plugin_installer.is_link_or_junction",
            lambda p: p == symlink_target,
        )

    res_sym_blocked = runner.invoke(cli, ["plugin", "install", "--target", "cursor"])
    assert res_sym_blocked.exit_code != 0
    assert "--force" in res_sym_blocked.output

    if created_real_symlink:
        res_sym_forced = runner.invoke(cli, ["plugin", "install", "--target", "cursor", "--force"])
        assert res_sym_forced.exit_code == 0, res_sym_forced.output
        assert not symlink_target.is_symlink()


def test_plugin_uninstall_clean_removal(isolated_home: Path) -> None:
    """Test #8: veas plugin uninstall removes VEAS-managed files without touching unrelated files."""
    runner = CliRunner()
    cursor_dir = resolve_target_dir("cursor", home=isolated_home)
    unrelated_skill = cursor_dir / "other-custom-skill" / "SKILL.md"
    unrelated_skill.parent.mkdir(parents=True)
    unrelated_skill.write_text("# keep me", encoding="utf-8")

    assert runner.invoke(cli, ["plugin", "install", "--target", "cursor"]).exit_code == 0
    assert (cursor_dir / "veas" / "SKILL.md").is_file()

    res_un = runner.invoke(cli, ["plugin", "uninstall", "--target", "cursor"])
    assert res_un.exit_code == 0, res_un.output
    assert not (cursor_dir / "veas" / "SKILL.md").exists()
    assert not (cursor_dir / PLUGIN_VERSION_FILE).exists()
    assert unrelated_skill.is_file()


def test_resolve_local_skill_dirs_fallback_chain(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test #9: _resolve_local_skill_dirs() resolves ./skills -> Antigravity plugin -> ~/.veas/skills."""
    ext_ws = tmp_path / "external_workspace"
    ext_ws.mkdir()
    monkeypatch.chdir(ext_ws)

    # 3. Fallback to ~/.veas/skills when neither ./skills nor Antigravity plugin exists
    fallback_dirs = _resolve_local_skill_dirs()
    assert fallback_dirs == [
        isolated_home / ".veas" / "skills" / "veas-director",
        isolated_home / ".veas" / "skills" / "veas",
    ]

    # 2. Antigravity plugin skills/ takes precedence over ~/.veas/skills
    ag_skills = (
        isolated_home / ".gemini" / "config" / "plugins" / "video-editor-agent-system" / "skills"
    )
    ag_skills.mkdir(parents=True)
    ag_dirs = _resolve_local_skill_dirs()
    assert ag_dirs == [ag_skills / "veas-director", ag_skills / "veas"]

    # 1. ./skills in CWD takes highest precedence
    (ext_ws / "skills").mkdir()
    cwd_dirs = _resolve_local_skill_dirs()
    assert cwd_dirs == [Path("skills") / "veas-director", Path("skills") / "veas"]


def test_plugin_install_target_all_with_workspace(isolated_home: Path, tmp_path: Path) -> None:
    """Test #10: --target all installs all 6 targets & workspace adapters; invalid target rejected."""
    workspace = tmp_path / "my_video_project"
    workspace.mkdir()
    runner = CliRunner()

    res = runner.invoke(
        cli,
        ["plugin", "install", "--target", "all", "--workspace", str(workspace)],
    )
    assert res.exit_code == 0, res.output

    for target in IDE_TARGETS:
        assert (resolve_target_dir(target, home=isolated_home) / PLUGIN_VERSION_FILE).is_file()

    assert (workspace / "AGENTS.md").is_file()
    assert (workspace / "CLAUDE.md").is_file()
    assert (workspace / ".windsurfrules").is_file()
    assert (workspace / ".github" / "copilot-instructions.md").is_file()
    assert (workspace / ".cursor" / "rules" / "veas.mdc").is_file()

    bad = runner.invoke(cli, ["plugin", "install", "--target", "invalid-ide"])
    assert bad.exit_code != 0


def test_pyproject_force_include_entries() -> None:
    """Test #11: [tool.hatch.build.targets.wheel.force-include] sources exist and target veas/ide_assets/."""
    pyproject_data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    force_include = pyproject_data["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    assert len(force_include) >= 7
    for src, dst in force_include.items():
        assert (REPO_ROOT / src).exists(), f"Missing force-include source: {src}"
        assert dst.startswith("veas/ide_assets/"), f"Unexpected destination: {dst}"
