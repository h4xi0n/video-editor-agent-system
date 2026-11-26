"""Integration and CLI tests for veas, veas-lite, and Antigravity skill manifest verification."""

import json
from pathlib import Path

from click.testing import CliRunner

from veas.cli.lite import cli as lite_cli
from veas.cli.main import cli as main_cli


def test_veas_help():
    """Scenario 51: veas --help prints full assembly subcommands and exits with code 0."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["--help"])
    assert result.exit_code == 0
    assert "assemble" in result.output
    assert "init" in result.output
    assert "probe" in result.output
    assert "qc" in result.output
    assert "render" in result.output


def test_veas_lite_help():
    """Scenario 52: veas-lite --help prints fast mode subcommands and exits with code 0."""
    runner = CliRunner()
    result = runner.invoke(lite_cli, ["--help"])
    assert result.exit_code == 0
    assert "cut" in result.output
    assert "sync" in result.output
    assert "caption" in result.output
    assert "duck" in result.output


def test_veas_init(tmp_path):
    """Scenario 53: veas init initializes .veas/ directory hierarchy."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["init", "--path", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / ".veas" / "context" / "assets").exists()
    assert (tmp_path / ".veas" / "context" / "qc").exists()
    assert (tmp_path / ".veas" / "context" / "edls").exists()
    assert (tmp_path / ".veas" / "handoffs").exists()
    assert (tmp_path / ".veas" / "scratch").exists()
    assert (tmp_path / "dist").exists()


def test_veas_probe():
    """Scenario 54: veas probe <file> runs ffprobe and outputs formatted MediaProbeManifest JSON."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["probe", "dummy.mp4"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "video_streams" in data
    assert "audio_streams" in data
    assert data["container_format"] is not None


def test_veas_qc():
    """Scenario 55: veas qc <file> dispatches Quality Quartet and returns status summary."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["qc", "dummy.mp4"])
    assert result.exit_code == 0
    assert "Overall QC Status:" in result.output
    assert "AV_SYNC" in result.output
    assert "COLOR" in result.output
    assert "LOUDNESS" in result.output
    assert "RENDER" in result.output


def test_veas_lite_cut():
    """Scenario 56: veas-lite cut --in 10.0 --out 20.0 input.mp4 compiles single-turn cut command."""
    runner = CliRunner()
    result = runner.invoke(
        lite_cli, ["cut", "--in", "10.0", "--out", "20.0", "input.mp4", "-o", "output.mp4"]
    )
    assert result.exit_code == 0
    assert "-ss 10.000" in result.output
    assert "-to 20.000" in result.output
    assert "-c copy" in result.output


def test_veas_lite_sync():
    """Scenario 57: veas-lite sync video.mp4 audio.wav computes offset and emits corrected command."""
    runner = CliRunner()
    result = runner.invoke(lite_cli, ["sync", "video.mp4", "audio.wav", "-o", "synced.mp4"])
    assert result.exit_code == 0
    assert "ffmpeg" in result.output
    assert "-c:v copy" in result.output
    assert "-c:a aac" in result.output


def test_skills_manifest_integrity():
    """Scenario 58: Validate all skill manifests in skills/ contain valid YAML frontmatter and required sections."""
    skills_dir = Path("skills")
    if not skills_dir.exists():
        # Might be run from tests directory or repo root
        skills_dir = Path(__file__).resolve().parent.parent / "skills"

    assert skills_dir.exists(), f"Skills directory not found at {skills_dir}"

    skill_folders = [d for d in skills_dir.iterdir() if d.is_dir()]
    assert len(skill_folders) >= 13, f"Expected at least 13 skills, found {len(skill_folders)}"

    for folder in skill_folders:
        skill_file = folder / "SKILL.md"
        assert skill_file.exists(), f"SKILL.md missing in {folder}"
        content = skill_file.read_text(encoding="utf-8")

        # Check YAML frontmatter
        assert content.startswith("---"), f"YAML frontmatter missing in {skill_file}"
        end_fm = content.find("---", 3)
        assert end_fm != -1, f"Closing YAML frontmatter missing in {skill_file}"

        frontmatter = content[3:end_fm]
        assert "name:" in frontmatter
        assert "description:" in frontmatter
        assert "disable-model-invocation: true" in frontmatter

        # Check required sections
        assert "## Responsibilities" in content
        assert "## Rules" in content
        assert "DONE" in content
