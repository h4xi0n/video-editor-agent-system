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
    assert len(skill_folders) >= 18, f"Expected at least 18 skills, found {len(skill_folders)}"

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


def test_veas_help_includes_veas02_commands():
    """VEAS-02: veas --help exposes detect-slowmo and build-storyline."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["--help"])
    assert result.exit_code == 0
    assert "detect-slowmo" in result.output
    assert "build-storyline" in result.output


def test_veas_detect_slowmo_cli(monkeypatch, tmp_path):
    """VEAS-02: veas detect-slowmo --json outputs valid SlowMotionPlan JSON."""
    from veas.models.creative import SlowMotionCandidate, SlowMotionPlan

    clip = tmp_path / "action.mp4"
    clip.write_bytes(b"")
    mock_plan = SlowMotionPlan(
        task_id="CLI-SLOW",
        target_fps=24.0,
        candidates=[
            SlowMotionCandidate(
                source_path=str(clip),
                start_sec=1.0,
                end_sec=4.0,
                source_fps=120.0,
                target_fps=24.0,
                recommended_speed=0.25,
                slowmo_score=0.9,
                fps_headroom_score=1.0,
                motion_burst_score=0.85,
                stability_score=0.9,
                use_minterpolate=False,
                rationale="120fps burst",
            )
        ],
    )
    monkeypatch.setattr(
        "veas.creative.slowmo_master.SlowMoMaster.build_slowmo_plan",
        lambda self, **_kw: mock_plan,
    )

    runner = CliRunner()
    out_file = tmp_path / "slowmo.json"
    result = runner.invoke(main_cli, ["detect-slowmo", str(clip), "--json", "-o", str(out_file)])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["task_id"] == "CLI-SLOW"
    assert len(parsed["candidates"]) == 1
    assert out_file.exists()


def test_veas_build_storyline_cli(monkeypatch, tmp_path):
    """VEAS-02: veas build-storyline --json outputs valid StorylinePlan JSON."""
    from veas.models.creative import MusicStructure, MusicZone, StoryBeat, StorylinePlan

    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"")
    track = tmp_path / "track.mp3"
    track.write_bytes(b"")

    mock_plan = StorylinePlan(
        task_id="CLI-STORY",
        theme="cinematic",
        music=MusicStructure(
            source_path=str(track),
            duration_sec=20.0,
            bpm=128.0,
            beat_times=[0.0, 0.5, 1.0],
            zones=[
                MusicZone(
                    zone_type="drop",
                    start_sec=10.0,
                    end_sec=15.0,
                    mean_energy=0.9,
                    peak_energy=1.0,
                )
            ],
            drop_timestamp_sec=12.0,
        ),
        beats=[
            StoryBeat(
                act="climax",
                source_path=str(clip),
                in_sec=0.0,
                out_sec=3.0,
                timeline_start_sec=12.0,
                timeline_end_sec=15.0,
                narrative_role="hero_slowmo",
            )
        ],
        total_duration_sec=15.0,
        act_summary={"climax": 1},
    )
    monkeypatch.setattr(
        "veas.creative.storyline_engine.StorylineEngine.build_storyline",
        lambda self, **_kw: mock_plan,
    )

    runner = CliRunner()
    out_file = tmp_path / "story.json"
    result = runner.invoke(
        main_cli,
        [
            "build-storyline",
            "--clips",
            str(clip),
            "--music",
            str(track),
            "--json",
            "-o",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["task_id"] == "CLI-STORY"
    assert out_file.exists()


def test_universal_agent_adapters_present():
    """VEAS-02: Verify all universal AI agent host adapters exist and are valid."""
    root = Path(__file__).resolve().parent.parent
    for rel in (
        "AGENTS.md",
        "CLAUDE.md",
        ".claude-plugin/plugin.json",
        ".cursor/rules/veas.mdc",
        ".cursor/commands/veas.md",
        ".cursor/commands/veas-lite.md",
        ".github/copilot-instructions.md",
        ".windsurfrules",
        ".clinerules",
    ):
        p = root / rel
        assert p.exists(), f"Missing adapter: {p}"
        assert p.read_text(encoding="utf-8").strip()

    claude_manifest = json.loads((root / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert claude_manifest["skills"] == "./skills"
    assert claude_manifest["version"] == "1.4.0"


def test_veas_help_includes_veas03_commands():
    """VEAS-03: veas --help exposes plan-transitions, plan-effects, and analyze-crop."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["--help"])
    assert result.exit_code == 0
    assert "plan-transitions" in result.output
    assert "plan-effects" in result.output
    assert "analyze-crop" in result.output


def test_veas_plan_transitions_cli(monkeypatch, tmp_path):
    """VEAS-03: veas plan-transitions --enabled --json outputs valid TransitionPlan JSON."""
    clip1 = tmp_path / "c1.mp4"
    clip2 = tmp_path / "c2.mp4"
    clip1.write_bytes(b"")
    clip2.write_bytes(b"")
    monkeypatch.setattr(
        "veas.creative.crop_analyzer.CropAnalyzer._probe_dimensions",
        lambda self, _p: (1920, 1080, 4.0),
    )

    runner = CliRunner()
    out_file = tmp_path / "transitions.json"
    result = runner.invoke(
        main_cli,
        [
            "plan-transitions",
            str(clip1),
            str(clip2),
            "--enabled",
            "--preset",
            "dissolve",
            "--json",
            "-o",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["enabled"] is True
    assert len(parsed["directives"]) == 1
    assert out_file.exists()


def test_veas_plan_effects_cli(tmp_path):
    """VEAS-03: veas plan-effects --effect film_grain --json outputs valid EffectsPlan JSON."""
    runner = CliRunner()
    out_file = tmp_path / "effects.json"
    result = runner.invoke(
        main_cli,
        [
            "plan-effects",
            "--effect",
            "film_grain",
            "--effect",
            "vignette",
            "--json",
            "-o",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["enabled"] is True
    assert [d["preset"] for d in parsed["directives"]] == ["film_grain", "vignette"]
    assert out_file.exists()


def test_veas_analyze_crop_cli(monkeypatch, tmp_path):
    """VEAS-03: veas analyze-crop --target-ar 9:16 --json outputs valid CropAnalysisResult JSON."""
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"")
    monkeypatch.setattr(
        "veas.creative.crop_analyzer.CropAnalyzer._probe_dimensions",
        lambda self, _p: (1920, 1080, 5.0),
    )
    monkeypatch.setattr(
        "veas.creative.crop_analyzer.CropAnalyzer._extract_gray_frames",
        lambda self, *_a, **_kw: [],
    )

    runner = CliRunner()
    result = runner.invoke(
        main_cli,
        ["analyze-crop", str(clip), "--target-ar", "9:16", "--json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["crop_required"] is True
    assert parsed["window"]["width"] == 608
    assert parsed["window"]["height"] == 1080
    assert parsed["ffmpeg_filter"] == "crop=608:1080:656:0"


def test_veas_help_includes_veas04_commands():
    """VEAS-04: veas --help exposes plan-photos, plan-overlays, and master-plan."""
    runner = CliRunner()
    result = runner.invoke(main_cli, ["--help"])
    assert result.exit_code == 0
    assert "plan-photos" in result.output
    assert "plan-overlays" in result.output
    assert "master-plan" in result.output


def test_veas_plan_photos_cli(tmp_path):
    """VEAS-04: veas plan-photos --json outputs valid PhotoPlan JSON."""
    runner = CliRunner()
    out_file = tmp_path / "photos.json"
    result = runner.invoke(
        main_cli,
        ["plan-photos", "a.jpg", "b.png", "--motion", "zoom_in", "--json", "-o", str(out_file)],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["enabled"] is True
    assert len(parsed["directives"]) == 2
    assert out_file.exists()


def test_veas_plan_overlays_cli(tmp_path):
    """VEAS-04: veas plan-overlays --json outputs valid OverlayPlan JSON."""
    runner = CliRunner()
    out_file = tmp_path / "overlays.json"
    result = runner.invoke(
        main_cli,
        [
            "plan-overlays",
            "--pip",
            "cam.mp4",
            "--watermark",
            "logo.png",
            "--lower-third",
            "Jane Doe",
            "--json",
            "-o",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["enabled"] is True
    assert len(parsed["directives"]) == 3
    assert out_file.exists()


def test_veas_master_plan_cli(tmp_path):
    """VEAS-04: veas master-plan --profile prores_hq --json outputs valid ProductionMasterPlan JSON."""
    runner = CliRunner()
    out_file = tmp_path / "master.json"
    result = runner.invoke(
        main_cli,
        ["master-plan", "--profile", "prores_hq", "--lufs", "-23", "--json", "-o", str(out_file)],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["preset"] == "prores_hq"
    assert parsed["passed"] is True
    assert out_file.exists()


def test_veas_plan_transitions_sfx_and_fetch_sfx_cli(monkeypatch, tmp_path):
    """VEAS-03 #10: CliRunner tests plan-transitions --sfx/--flare-asset and fetch-sfx."""
    from veas.creative.sfx_fetcher import OpenverseSfxError, OpenverseSfxResult

    clip_a = tmp_path / "a.mp4"
    clip_b = tmp_path / "b.mp4"
    leak = tmp_path / "leak.mp4"
    clip_a.write_bytes(b"")
    clip_b.write_bytes(b"")
    leak.write_bytes(b"")
    monkeypatch.setattr(
        "veas.creative.crop_analyzer.CropAnalyzer._probe_dimensions",
        lambda self, _p: (1920, 1080, 4.0),
    )

    runner = CliRunner()
    res = runner.invoke(
        main_cli,
        [
            "plan-transitions",
            str(clip_a),
            str(clip_b),
            "--enabled",
            "--preset",
            "flare_leak",
            "--sfx",
            "--sfx-preset",
            "flare_shimmer",
            "--sfx-gain-db",
            "-4.5",
            "--flare-asset",
            str(leak),
            "--json",
        ],
    )
    assert res.exit_code == 0
    parsed = json.loads(res.output)
    assert parsed["enabled"] is True
    assert parsed["directives"][0]["flare"]["mode"] == "overlay_asset"
    assert parsed["directives"][0]["sfx"]["preset"] == "flare_shimmer"
    assert parsed["directives"][0]["sfx"]["gain_db"] == -4.5

    # Mocked fetch-sfx success
    fake_path = tmp_path / "whoosh_1.wav"
    fake_path.write_bytes(b"RIFF")
    monkeypatch.setattr(
        "veas.creative.sfx_fetcher.OpenverseSfxClient.fetch_to_cache",
        lambda self, query, cache_dir=None: OpenverseSfxResult(
            id="1",
            title="Whoosh",
            license="cc0",
            url="https://example.com/w.wav",
            local_path=fake_path,
        ),
    )
    fetch_ok = runner.invoke(
        main_cli,
        ["fetch-sfx", "whoosh", "--cache-dir", str(tmp_path), "--json"],
    )
    assert fetch_ok.exit_code == 0
    assert json.loads(fetch_ok.output)["license"] == "cc0"

    # Mocked fetch-sfx HTTP error -> non-zero exit
    def raise_err(*_a, **_kw):
        raise OpenverseSfxError("HTTP 429 rate limited")

    monkeypatch.setattr("veas.creative.sfx_fetcher.OpenverseSfxClient.fetch_to_cache", raise_err)
    fetch_err = runner.invoke(main_cli, ["fetch-sfx", "whoosh", "--cache-dir", str(tmp_path)])
    assert fetch_err.exit_code != 0
    assert "429" in fetch_err.output


def test_veas_decide_transitions_and_plan_transitions_editorial_cli(monkeypatch, tmp_path):
    """VEAS-04 #10: CLI tests for decide-transitions and plan-transitions --editorial auto --backend auto."""
    clip_a = tmp_path / "a.mp4"
    clip_b = tmp_path / "b.mp4"
    clip_a.write_bytes(b"a")
    clip_b.write_bytes(b"b")
    deltas_json = tmp_path / "deltas.json"
    deltas_json.write_text("[0.85]", encoding="utf-8")

    monkeypatch.setattr(
        "veas.creative.crop_analyzer.CropAnalyzer._probe_dimensions",
        lambda self, p: (1920, 1080, 4.0),
    )

    runner = CliRunner()
    res_decide = runner.invoke(
        main_cli,
        [
            "decide-transitions",
            str(clip_a),
            str(clip_b),
            "--enabled",
            "--editorial",
            "auto",
            "--backend",
            "auto",
            "--scene-deltas",
            str(deltas_json),
            "--json",
        ],
    )
    assert res_decide.exit_code == 0
    decided = json.loads(res_decide.output)
    assert decided["enabled"] is True
    assert decided["editorial_mode"] == "auto"
    assert decided["directives"][0]["edit_type"] == "transition"
    assert decided["directives"][0]["preset"] == "luma_fade"

    res_plan_auto = runner.invoke(
        main_cli,
        [
            "plan-transitions",
            str(clip_a),
            str(clip_b),
            "--enabled",
            "--editorial",
            "auto",
            "--backend",
            "auto",
            "--json",
        ],
    )
    assert res_plan_auto.exit_code == 0
    planned_auto = json.loads(res_plan_auto.output)
    assert planned_auto["editorial_mode"] == "auto"
    assert planned_auto["directives"][0]["edit_type"] == "hard_cut"
