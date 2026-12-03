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


def _make_cli_reference(video_path: Path):
    from veas.models.creative import (
        AudioProfile,
        DominantPalette,
        MotionProfile,
        ReferenceAnalysis,
        ShotBoundary,
    )

    palette = DominantPalette(
        hex_colors=["#FFAA00"],
        lab_centroids=[[60.0, 12.0, 20.0]],
        saturation_mean=0.65,
        brightness_mean=0.65,
    )
    return ReferenceAnalysis(
        source_path=str(video_path.resolve()),
        duration_sec=4.0,
        shot_boundaries=[
            ShotBoundary(start_sec=0.0, end_sec=2.0, duration_sec=2.0, dominant_palette=palette),
            ShotBoundary(start_sec=2.0, end_sec=4.0, duration_sec=2.0, dominant_palette=palette),
        ],
        audio=AudioProfile(
            bpm=124.0,
            beat_times=[0.5, 1.0, 1.5],
            spectral_centroid_mean=2400.0,
            zcr_mean=0.05,
            energy_envelope=[0.5, 0.6],
            tempo_stability=0.04,
        ),
        motion=MotionProfile(mean_magnitude=4.5, peak_magnitude=7.0, motion_class="gentle"),
        palette=palette,
        avg_shot_duration_sec=2.0,
        cut_rhythm_class="fast",
    )


def test_analyze_reference_trends_cli(monkeypatch, tmp_path):
    """VEAS-05 #16: analyze-reference --learn/--no-learn, --tags, and --global sanitization."""
    monkeypatch.chdir(tmp_path)
    global_dir = tmp_path / "global_creative"
    monkeypatch.setattr(
        "veas.creative.trend_learner.TrendLearner.global_store_dir",
        classmethod(lambda cls: global_dir),
    )

    video = tmp_path / "secret_dir" / "sample_ref.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"fake")

    monkeypatch.setattr(
        "veas.creative.reference_analyzer.ReferenceAnalyzer.analyze",
        lambda self, p: _make_cli_reference(Path(p)),
    )

    runner = CliRunner()
    # --no-learn writes nothing to .veas/creative
    res_no = runner.invoke(main_cli, ["analyze-reference", str(video), "--no-learn"])
    assert res_no.exit_code == 0
    assert not (tmp_path / ".veas" / "creative" / "observations.jsonl").exists()

    # Default --learn + --tags + --global
    res_yes = runner.invoke(
        main_cli,
        ["analyze-reference", str(video), "--tags", "tech,youtube", "--global"],
    )
    assert res_yes.exit_code == 0
    local_obs = tmp_path / ".veas" / "creative" / "observations.jsonl"
    global_obs = global_dir / "observations.jsonl"
    assert local_obs.exists()
    assert (tmp_path / ".veas" / "creative" / "style_memory.json").exists()
    assert global_obs.exists()

    global_text = global_obs.read_text(encoding="utf-8")
    assert "sample_ref.mp4" in global_text
    assert "secret_dir" not in global_text
    assert "tech" in global_text


def test_trends_cli_show_rebuild_reset(monkeypatch, tmp_path):
    """VEAS-05 #17: veas trends show [--json], rebuild, and reset [--hard]."""
    monkeypatch.chdir(tmp_path)
    global_dir = tmp_path / "global_creative"
    monkeypatch.setattr(
        "veas.creative.trend_learner.TrendLearner.global_store_dir",
        classmethod(lambda cls: global_dir),
    )

    runner = CliRunner()
    empty_res = runner.invoke(main_cli, ["trends", "show"])
    assert empty_res.exit_code == 0
    assert "No creative trend memory found" in empty_res.output

    # Populate via TrendLearner
    from veas.creative.trend_learner import TrendLearner

    learner = TrendLearner()
    video = tmp_path / "demo.mp4"
    video.write_bytes(b"x")
    learner.record_reference(_make_cli_reference(video), tags=["vlog"], task_id="CLI-1")

    rebuild_res = runner.invoke(main_cli, ["trends", "rebuild", "--alpha", "0.3"])
    assert rebuild_res.exit_code == 0
    assert "1 positive observations" in rebuild_res.output

    show_json = runner.invoke(main_cli, ["trends", "show", "--json"])
    assert show_json.exit_code == 0
    data = json.loads(show_json.output)
    assert data["positive_observations"] == 1

    reset_hard = runner.invoke(main_cli, ["trends", "reset", "--hard"])
    assert reset_hard.exit_code == 0
    assert not learner.observations_path.exists()


def test_assemble_trends_cli(monkeypatch, tmp_path):
    """VEAS-05 #18: veas assemble --apply-trends --trend-weight --learn-trends --global."""
    monkeypatch.chdir(tmp_path)
    global_dir = tmp_path / "global_creative"
    monkeypatch.setattr(
        "veas.creative.trend_learner.TrendLearner.global_store_dir",
        classmethod(lambda cls: global_dir),
    )

    from veas.creative.trend_learner import TrendLearner

    g_learner = TrendLearner(global_dir)
    video = tmp_path / "g.mp4"
    video.write_bytes(b"x")
    g_learner.record_reference(_make_cli_reference(video), task_id="G-1")
    g_learner.rebuild_profile()

    runner = CliRunner()
    res = runner.invoke(
        main_cli,
        [
            "assemble",
            "Make a fast tech video",
            "--task-id",
            "ASM-TREND",
            "--apply-trends",
            "--trend-weight",
            "0.4",
            "--learn-trends",
            "--global",
        ],
    )
    assert res.exit_code == 0
    assert "Applying global trend profile" in res.output

    from veas.core.handoff_io import read_handoff

    brief = read_handoff(tmp_path / ".veas" / "handoffs" / "ASM-TREND.md")
    assert brief.apply_trends is True
    assert brief.learn_trends is True


def test_veas_fonts_analyze_text_style_and_lite_caption_cli(monkeypatch, tmp_path):
    """VEAS-05 #14: CLI tests for veas fonts, analyze-text-style, plan-overlays, and veas-lite caption."""
    from veas.cli.lite import cli as lite_cli
    from veas.models.creative import FontCatalogEntry, FontLicenseTier, TextStyleProfile

    runner = CliRunner()

    # 1. veas fonts list --script ml --json
    res_list = runner.invoke(
        main_cli, ["fonts", "list", "--script", "ml", "--fonts-dir", str(tmp_path), "--json"]
    )
    assert res_list.exit_code == 0
    ml_fonts = json.loads(res_list.output)
    assert any(f["family"] == "Noto Sans Malayalam" for f in ml_fonts)

    # 2. veas fonts scan-personal
    personal_dir = tmp_path / "personal"
    personal_dir.mkdir(parents=True)
    (personal_dir / "MyFont.ttf").write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)
    res_scan = runner.invoke(
        main_cli, ["fonts", "scan-personal", "--fonts-dir", str(tmp_path), "--json"]
    )
    assert res_scan.exit_code == 0
    scanned = json.loads(res_scan.output)
    assert len(scanned) == 1
    assert scanned[0]["license_tier"] == "PERSONAL_USE_ONLY"

    # 3. veas fonts fetch (mocked)
    fetched_path = tmp_path / "oss" / "Manjari-Regular.ttf"
    fetched_path.parent.mkdir(parents=True)
    fetched_path.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)
    monkeypatch.setattr(
        "veas.creative.font_manager.FontManager.fetch_font",
        lambda self, family, timeout_sec=15.0: FontCatalogEntry(
            family=family,
            scripts=["ml"],
            license="OFL-1.1",
            license_tier=FontLicenseTier.OSS,
            filename="Manjari-Regular.ttf",
            local_path=fetched_path,
        ),
    )
    res_fetch = runner.invoke(
        main_cli, ["fonts", "fetch", "Manjari", "--fonts-dir", str(tmp_path), "--json"]
    )
    assert res_fetch.exit_code == 0
    assert json.loads(res_fetch.output)["family"] == "Manjari"

    # 4. veas analyze-text-style
    ref_img = tmp_path / "ref.png"
    ref_img.write_bytes(b"PNG")
    cutout_out = tmp_path / "cutout.png"
    monkeypatch.setattr(
        "veas.creative.reference_analyzer.ReferenceAnalyzer.extract_text_style",
        lambda self, *a, **kw: TextStyleProfile(fill_hex="#FFEE00", pill_hex="#111111"),
    )
    monkeypatch.setattr(
        "veas.creative.reference_analyzer.ReferenceAnalyzer.extract_text_cutout",
        lambda self, _src, out, **kw: Path(out),
    )
    res_style = runner.invoke(
        main_cli,
        ["analyze-text-style", str(ref_img), "--cutout-out", str(cutout_out), "--json"],
    )
    assert res_style.exit_code == 0
    assert json.loads(res_style.output)["fill_hex"] == "#FFEE00"

    # 5. veas plan-overlays --font-family --text-style --render-png
    style_json = tmp_path / "style.json"
    style_json.write_text(TextStyleProfile(fill_hex="#FFFFFF").model_dump_json(), encoding="utf-8")
    fake_png = tmp_path / "l3.png"
    fake_png.write_bytes(b"PNG")
    monkeypatch.setattr(
        "veas.creative.font_manager.FontManager.resolve_font",
        lambda self, **kw: (
            FontCatalogEntry(
                family="Noto Sans Malayalam",
                scripts=["ml"],
                license="OFL-1.1",
                license_tier=FontLicenseTier.OSS,
                filename="NotoSansMalayalam-Regular.ttf",
                local_path=fetched_path,
            ),
            None,
        ),
    )
    monkeypatch.setattr(
        "veas.creative.text_renderer.TextRenderer.render_text_png",
        lambda self, *a, **kw: fake_png,
    )
    res_ov = runner.invoke(
        main_cli,
        [
            "plan-overlays",
            "--lower-third",
            "മലയാളം",
            "--font-family",
            "Noto Sans Malayalam",
            "--text-style",
            str(style_json),
            "--render-png",
            "--json",
        ],
    )
    assert res_ov.exit_code == 0
    ov_plan = json.loads(res_ov.output)
    assert ov_plan["directives"][0]["source_path"] == str(fake_png)
    assert ov_plan["directives"][0]["render_as_png"] is True

    # 6. veas-lite caption --fonts-dir
    res_lite = runner.invoke(
        lite_cli,
        ["caption", "video.mp4", "subs.srt", "--fonts-dir", r"C:\fonts\oss"],
    )
    assert res_lite.exit_code == 0
    assert r"fontsdir=C\:/fonts/oss" in res_lite.output


def test_luts_cli_subcommands(monkeypatch, tmp_path):
    """VEAS-06 #14: veas luts list|scan-personal|generate-moods|fetch with --luts-dir & --json."""
    luts_root = tmp_path / "luts"
    personal_dir = luts_root / "personal"
    personal_dir.mkdir(parents=True)
    (personal_dir / "RocketStock_Sample.cube").write_text(
        "LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n",
        encoding="utf-8",
    )

    runner = CliRunner()

    # 1. luts list --json
    res_list = runner.invoke(
        main_cli,
        ["luts", "list", "--luts-dir", str(luts_root), "--json"],
    )
    assert res_list.exit_code == 0
    listed = json.loads(res_list.output)
    assert any(e["name"] == "Kodak Portra 400" for e in listed)
    assert any(
        e["name"] == "RocketStock_Sample" and e["license_tier"] == "PERSONAL_USE_ONLY"
        for e in listed
    )

    # 2. luts scan-personal --json
    res_scan = runner.invoke(
        main_cli,
        ["luts", "scan-personal", "--luts-dir", str(luts_root), "--json"],
    )
    assert res_scan.exit_code == 0
    scanned = json.loads(res_scan.output)
    assert len(scanned) == 1
    assert scanned[0]["license_tier"] == "PERSONAL_USE_ONLY"

    # 3. luts generate-moods --json
    res_gen = runner.invoke(
        main_cli,
        ["luts", "generate-moods", "--luts-dir", str(luts_root), "--json"],
    )
    assert res_gen.exit_code == 0
    generated = json.loads(res_gen.output)
    assert len(generated) == 8
    for p in generated.values():
        assert Path(p).exists()

    # 4. luts fetch --json (mocked network)
    from veas.models.creative import LutCatalogEntry, LutLicenseTier

    fetched_path = luts_root / "oss" / "kodak_portra_400.cube"
    fetched_path.parent.mkdir(parents=True, exist_ok=True)
    fetched_path.write_text("LUT_3D_SIZE 2\n", encoding="utf-8")
    monkeypatch.setattr(
        "veas.creative.lut_manager.LutManager.fetch_lut",
        lambda self, name, **kw: LutCatalogEntry(
            name="Kodak Portra 400",
            category="film_stock",
            license="MIT",
            license_tier=LutLicenseTier.OSS,
            filename="kodak_portra_400.cube",
            local_path=fetched_path,
        ),
    )
    res_fetch = runner.invoke(
        main_cli,
        ["luts", "fetch", "Kodak Portra 400", "--luts-dir", str(luts_root), "--json"],
    )
    assert res_fetch.exit_code == 0
    fetched = json.loads(res_fetch.output)
    assert fetched["local_path"] == str(fetched_path)


def test_veas06_cli_look01_grade_and_reel_versioning(tmp_path) -> None:
    """VEAS-06 #12: CLI look01-grade, look01-reel, non-destructive _edit_vN.mp4, and edit.json."""
    import json

    from click.testing import CliRunner

    from veas.cli.main import cli, resolve_next_edit_version

    runner = CliRunner()
    c1 = tmp_path / "c1.mp4"
    c2 = tmp_path / "c2.mp4"
    c1.write_bytes(b"fake1")
    c2.write_bytes(b"fake2")

    res_grade = runner.invoke(
        cli,
        ["look01-grade", str(c1), "--lut-variant", "33", "--source-profile", "rec709", "--json"],
    )
    assert res_grade.exit_code == 0, res_grade.output
    grade_payload = json.loads(res_grade.output)
    assert grade_payload["warning"] is not None
    assert any("rgb48le" in str(x) for x in grade_payload["cmd"])

    out_dir = tmp_path / "dist"
    res_reel1 = runner.invoke(
        cli,
        [
            "look01-reel",
            str(c1),
            str(c2),
            "--project",
            "ktm",
            "--output-dir",
            str(out_dir),
            "--json",
        ],
    )
    assert res_reel1.exit_code == 0, res_reel1.output
    p1 = json.loads(res_reel1.output)
    assert p1["version"] == 1
    assert p1["video_output"].endswith("ktm_edit_v1.mp4")
    assert (out_dir / "edit.json").is_file()

    (out_dir / "ktm_edit_v1.mp4").write_bytes(b"rendered_v1")
    v2, v2_path, _ = resolve_next_edit_version(out_dir, "ktm")
    assert v2 == 2
    assert v2_path.name == "ktm_edit_v2.mp4"


def test_veas07_cli_discover_audio_and_audio_query_wiring(tmp_path: Path, monkeypatch) -> None:
    """VEAS-07 #13: discover-audio, build-storyline --audio-query, look01-reel --audio-query, assemble --audio-query."""
    import json

    from click.testing import CliRunner

    from veas.cli.main import cli
    from veas.core.handoff_io import read_handoff
    from veas.creative.audio_discovery import AudioDiscoveryService
    from veas.models.creative import AudioAcquisitionResult

    monkeypatch.chdir(tmp_path)
    wav = tmp_path / "cached_track.wav"
    wav.write_bytes(b"RIFF....WAVE")

    fake_result = AudioAcquisitionResult(
        query="epic trailer",
        provider="openverse",
        track_id="ov1",
        title="Epic Trailer",
        local_path=wav,
        duration_sec=12.0,
        sample_rate_hz=44100,
        cache_hit=False,
        license_tier="cc0_pdm",
        license_warning=None,
    )
    monkeypatch.setattr(
        AudioDiscoveryService,
        "discover_and_fetch",
        lambda self, req: fake_result,
    )

    runner = CliRunner()

    # 1. discover-audio --json
    res_disc = runner.invoke(cli, ["discover-audio", "epic trailer", "--cc0-only", "--json"])
    assert res_disc.exit_code == 0, res_disc.output
    disc_payload = json.loads(res_disc.output)
    assert disc_payload["track_id"] == "ov1"
    assert disc_payload["license_tier"] == "cc0_pdm"

    # 2. assemble --audio-query persists audio_query in handoff
    res_asm = runner.invoke(
        cli, ["assemble", "Create reel", "--task-id", "V7-ASM", "--audio-query", "epic trailer"]
    )
    assert res_asm.exit_code == 0, res_asm.output
    handoff = read_handoff(tmp_path / ".veas" / "handoffs" / "V7-ASM.md")
    assert handoff.audio_query == "epic trailer"

    # 3. build-storyline with neither --music nor --audio-query fails cleanly
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"fake_clip")
    res_bad_bs = runner.invoke(cli, ["build-storyline", "--clips", str(clip)])
    assert res_bad_bs.exit_code != 0

    # 3b. build-storyline --audio-query succeeds without --music
    from veas.creative.storyline_engine import StorylineEngine
    from veas.models.creative import MusicStructure, MusicZone, StoryBeat, StorylinePlan

    fake_storyline = StorylinePlan(
        task_id="BS-V7",
        theme="cinematic",
        total_duration_sec=4.0,
        music=MusicStructure(
            source_path=str(wav),
            duration_sec=12.0,
            bpm=120.0,
            beat_times=[0.5, 1.0],
            zones=[
                MusicZone(
                    zone_type="drop",
                    start_sec=2.0,
                    end_sec=4.0,
                    mean_energy=0.9,
                    peak_energy=1.0,
                )
            ],
            drop_timestamp_sec=2.0,
        ),
        beats=[
            StoryBeat(
                act="hook",
                source_path=str(clip),
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=0.0,
                timeline_end_sec=4.0,
                narrative_role="opener",
            )
        ],
    )
    monkeypatch.setattr(StorylineEngine, "build_storyline", lambda self, **kw: fake_storyline)
    res_ok_bs = runner.invoke(
        cli, ["build-storyline", "--clips", str(clip), "--audio-query", "epic trailer", "--json"]
    )
    assert res_ok_bs.exit_code == 0, res_ok_bs.output
    assert "BS-V7" in res_ok_bs.output

    # 4. look01-reel --audio-query resolves music_path into edit.json
    out_dir = tmp_path / "dist"
    res_reel = runner.invoke(
        cli,
        [
            "look01-reel",
            str(clip),
            "--audio-query",
            "epic trailer",
            "--cc0-only",
            "--output-dir",
            str(out_dir),
            "--json",
        ],
    )
    assert res_reel.exit_code == 0, res_reel.output
    reel_payload = json.loads(res_reel.output)
    assert reel_payload["plan"]["music_path"] == str(wav)


def test_veas07_cli_analyze_reference_and_trends_rebuild_sidecar_isolated(
    tmp_path: Path, monkeypatch
) -> None:
    """VEAS-07 #14: analyze-reference and trends rebuild write sidecars into tmp_path/skills/ only."""
    from click.testing import CliRunner

    from veas.cli.main import cli
    from veas.creative.reference_analyzer import ReferenceAnalyzer
    from veas.models.creative import (
        AudioProfile,
        DominantPalette,
        MotionProfile,
        ReferenceAnalysis,
        ShotBoundary,
    )

    monkeypatch.chdir(tmp_path)
    for skill_name in ("veas-director", "veas"):
        (tmp_path / "skills" / skill_name).mkdir(parents=True)

    video = tmp_path / "ref.mp4"
    video.write_bytes(b"fake_video")

    palette = DominantPalette(
        hex_colors=["#142850"],
        lab_centroids=[[40.0, -5.0, 10.0]],
        saturation_mean=0.6,
        brightness_mean=0.5,
    )
    fake_analysis = ReferenceAnalysis(
        source_path=str(video),
        duration_sec=10.0,
        shot_boundaries=[
            ShotBoundary(start_sec=0.0, end_sec=2.5, duration_sec=2.5, dominant_palette=palette),
            ShotBoundary(start_sec=2.5, end_sec=5.0, duration_sec=2.5, dominant_palette=palette),
        ],
        avg_shot_duration_sec=2.5,
        cut_rhythm_class="fast",
        palette=palette,
        motion=MotionProfile(mean_magnitude=4.0, peak_magnitude=8.0, motion_class="gentle"),
        audio=AudioProfile(
            bpm=128.0,
            beat_times=[0.5, 1.0],
            spectral_centroid_mean=2200.0,
            zcr_mean=0.05,
            energy_envelope=[0.5, 0.7],
            tempo_stability=0.9,
        ),
    )
    monkeypatch.setattr(ReferenceAnalyzer, "analyze", lambda self, p: fake_analysis)

    runner = CliRunner()
    res_ar = runner.invoke(cli, ["analyze-reference", str(video), "--task-id", "AR-V7"])
    assert res_ar.exit_code == 0, res_ar.output
    assert (tmp_path / "skills" / "veas-director" / "references" / "learned_trends.md").is_file()
    assert (tmp_path / "skills" / "veas" / "references" / "learned_trends.md").is_file()

    # Delete sidecars and verify trends rebuild regenerates them
    (tmp_path / "skills" / "veas-director" / "references" / "learned_trends.md").unlink()
    res_rb = runner.invoke(cli, ["trends", "rebuild"])
    assert res_rb.exit_code == 0, res_rb.output
    assert (tmp_path / "skills" / "veas-director" / "references" / "learned_trends.md").is_file()
