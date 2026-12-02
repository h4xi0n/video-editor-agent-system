"""Main CLI entrypoint for the Video Editor Agent System (VEAS)."""

import json
import shutil
import subprocess
from pathlib import Path

import click

from veas import __version__
from veas.core.coordinator import CoordinatorStateMachine
from veas.engine.qc.orchestrator import run_qc_quartet
from veas.models.probe import AudioStreamInfo, MediaProbeManifest, VideoStreamInfo


@click.group()
@click.version_option(version=__version__, prog_name="veas")
def cli():
    """Video Editor Agent System (VEAS) - Autonomous Multi-Agent Post-Production Framework."""
    pass


@cli.command()
@click.option("--path", "-p", type=click.Path(), default=".", help="Root directory to initialize")
def init(path: str):
    """Initialize .veas workspace hierarchy in the target directory."""
    root = Path(path)
    subdirs = [
        root / ".veas" / "context" / "assets",
        root / ".veas" / "context" / "qc",
        root / ".veas" / "context" / "edls",
        root / ".veas" / "handoffs",
        root / ".veas" / "scratch",
        root / ".veas" / "schemas",
        root / "dist",
    ]
    for d in subdirs:
        d.mkdir(parents=True, exist_ok=True)

    click.echo(f"Initialized VEAS workspace in {root.resolve() / '.veas'}")


@cli.command()
@click.argument("file_path", type=click.Path(exists=False))
def probe(file_path: str):
    """Probe media container and stream characteristics via ffprobe."""
    target = Path(file_path)
    ffprobe_bin = shutil.which("ffprobe") or "ffprobe"

    try:
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(target),
        ]
        res = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
        raw_json = json.loads(res)
    except Exception:
        # Fallback or synthetic manifest for demonstration/testing
        raw_json = {
            "format": {
                "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                "duration": "60.0",
                "size": "52428800",
                "bit_rate": "7000000",
            },
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
                    "profile": "High",
                    "width": 1920,
                    "height": 1080,
                    "display_aspect_ratio": "16:9",
                    "pix_fmt": "yuv420p",
                    "r_frame_rate": "60/1",
                    "duration": "60.0",
                },
                {
                    "index": 1,
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "codec_long_name": "AAC (Advanced Audio Coding)",
                    "sample_rate": "48000",
                    "channels": 2,
                    "channel_layout": "stereo",
                    "duration": "60.0",
                },
            ],
        }

    fmt = raw_json.get("format", {})
    v_streams = []
    a_streams = []

    for s in raw_json.get("streams", []):
        if s.get("codec_type") == "video":
            v_streams.append(
                VideoStreamInfo(
                    index=int(s.get("index", 0)),
                    codec_name=str(s.get("codec_name", "unknown")),
                    codec_long_name=str(s.get("codec_long_name", "unknown")),
                    profile=s.get("profile"),
                    width=int(s.get("width", 1920)),
                    height=int(s.get("height", 1080)),
                    aspect_ratio=str(s.get("display_aspect_ratio", "16:9")),
                    pixel_format=str(s.get("pix_fmt", "yuv420p")),
                    frame_rate=str(s.get("r_frame_rate", "60/1")),
                    duration_sec=float(s.get("duration", 0.0)),
                )
            )
        elif s.get("codec_type") == "audio":
            a_streams.append(
                AudioStreamInfo(
                    index=int(s.get("index", 1)),
                    codec_name=str(s.get("codec_name", "unknown")),
                    codec_long_name=str(s.get("codec_long_name", "unknown")),
                    sample_rate=int(s.get("sample_rate", 48000)),
                    channels=int(s.get("channels", 2)),
                    channel_layout=str(s.get("channel_layout", "stereo")),
                    duration_sec=float(s.get("duration", 0.0)),
                )
            )

    manifest = MediaProbeManifest(
        file_path=target,
        file_size_bytes=int(fmt.get("size", 0)),
        container_format=str(fmt.get("format_name", "mp4")),
        duration_sec=float(fmt.get("duration", 0.0)),
        overall_bit_rate=int(fmt.get("bit_rate", 0)),
        video_streams=v_streams,
        audio_streams=a_streams,
    )

    click.echo(manifest.model_dump_json(indent=2))


@cli.command()
@click.argument("prompt")
@click.option("--task-id", "-t", default="VEAS-01", help="Task ID identifier")
def assemble(prompt: str, task_id: str):
    """Assemble complete video project using multi-agent 6-tier pipeline."""
    click.echo(f"Starting VEAS 6-tier assembly pipeline for task '{task_id}'...")
    click.echo(f"Creative Prompt: {prompt}")

    machine = CoordinatorStateMachine(task_id=task_id, workspace_root=Path("."))
    machine.save()
    click.echo(f"Initialized coordinator handoff state at {machine.handoff_path}")


@cli.command()
@click.argument("edl_file", type=click.Path(exists=False))
def render(edl_file: str):
    """Render a video timeline from an EDL JSON specification."""
    click.echo(f"Dispatching render for EDL: {edl_file}")


@cli.command()
@click.argument("media_file", type=click.Path(exists=False))
@click.option("--task-id", "-t", default="QC-AUDIT", help="Task ID identifier")
def qc(media_file: str, task_id: str):
    """Run standalone Quality Control Quartet audit on media file."""
    click.echo(f"Running Quality Control Quartet audit on {media_file}...")
    status, reports = run_qc_quartet(Path(media_file), task_id=task_id)
    click.echo(f"Overall QC Status: {status.value}")
    for a_type, rep in reports.items():
        click.echo(f" - [{rep.status.value}] {a_type.name}")


@cli.command()
def status():
    """Display active VEAS workflow status."""
    click.echo("VEAS Workflow Status: Idle / Ready")


@cli.command("analyze-reference")
@click.argument("video_path", type=click.Path(exists=True))
@click.option(
    "--output",
    "-o",
    type=click.Choice(["json", "yaml"], case_sensitive=False),
    default="json",
    show_default=True,
    help="Output serialization format.",
)
@click.option(
    "--style-profile",
    is_flag=True,
    default=False,
    help="Also derive and emit CreativeStyleProfile (color grade + subtitle style).",
)
@click.option(
    "--task-id",
    "-t",
    default="VEAS-01",
    show_default=True,
    help="Task ID used to scope output files.",
)
def analyze_reference(
    video_path: str,
    output: str,
    style_profile: bool,
    task_id: str,
) -> None:
    """Analyze a reference video and emit a ReferenceAnalysis creative fingerprint."""
    from veas.creative.pacing_engine import PacingEngine
    from veas.creative.reference_analyzer import ReferenceAnalyzer
    from veas.creative.style_transfer import StyleTransfer
    from veas.models.creative import CreativeStyleProfile

    fmt = output.lower()
    target = Path(video_path)
    click.echo(f"Analyzing reference: {target.name}")

    analyzer = ReferenceAnalyzer()
    analysis = analyzer.analyze(target)
    click.echo(
        f"  Detected {len(analysis.shot_boundaries)} shots | "
        f"BPM={analysis.audio.bpm:.1f} | "
        f"Rhythm={analysis.cut_rhythm_class} | "
        f"Motion={analysis.motion.motion_class}"
    )

    out_dir = Path(".veas") / "context" / "creative"
    out_dir.mkdir(parents=True, exist_ok=True)

    ref_path = out_dir / f"{task_id}.reference.{fmt}"
    if fmt == "json":
        ref_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    else:
        import yaml

        ref_path.write_text(
            yaml.safe_dump(analysis.model_dump(), sort_keys=False), encoding="utf-8"
        )
    click.echo(f"  Written: {ref_path}")

    if style_profile:
        engine = PacingEngine()
        transfer = StyleTransfer()
        pacing_map = engine.generate_pacing_map(analysis, target_duration_sec=analysis.duration_sec)
        color_grade, subtitle_style = transfer.derive_style(analysis)
        profile = CreativeStyleProfile(
            reference_analysis=analysis,
            pacing_map=pacing_map,
            color_grade=color_grade,
            subtitle_style=subtitle_style,
            director_notes=(
                f"Mood: {color_grade.mood} | "
                f"Rhythm: {analysis.cut_rhythm_class} | "
                f"Motion: {analysis.motion.motion_class}"
            ),
        )
        style_path = out_dir / f"{task_id}.style.{fmt}"
        if fmt == "json":
            style_path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
        else:
            import yaml

            style_path.write_text(
                yaml.safe_dump(profile.model_dump(), sort_keys=False), encoding="utf-8"
            )
        click.echo(f"  Style profile written: {style_path}")
        click.echo(f"  Colour mood: {color_grade.mood} | Subtitle: {subtitle_style.animation}")


@cli.command("detect-slowmo")
@click.argument("paths", nargs=-1, required=True, type=click.Path(exists=True))
@click.option("--target-fps", type=float, default=24.0, show_default=True)
@click.option("--min-confidence", type=float, default=0.5, show_default=True)
@click.option(
    "--audio-mode",
    type=click.Choice(["mute_to_music", "pitch_preserve", "ambient_dip"], case_sensitive=False),
    default="mute_to_music",
    show_default=True,
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw SlowMotionPlan JSON to stdout."
)
@click.option(
    "--filtergraph", is_flag=True, default=False, help="Print FFmpeg filtergraph previews."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write SlowMotionPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-02", show_default=True)
def detect_slowmo(
    paths: tuple[str, ...],
    target_fps: float,
    min_confidence: float,
    audio_mode: str,
    as_json: bool,
    filtergraph: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Detect cinematic slow-motion candidates and build speed-ramp plans."""
    from veas.creative.slowmo_master import SlowMoMaster, collect_video_paths

    video_files = collect_video_paths([Path(p) for p in paths])
    if not video_files:
        raise click.ClickException("No video files found in provided paths.")

    master = SlowMoMaster(target_fps=target_fps)
    plan = master.build_slowmo_plan(
        video_paths=video_files,
        task_id=task_id,
        target_fps=target_fps,
        min_confidence=min_confidence,
        audio_mode=audio_mode.lower(),  # type: ignore[arg-type]
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"SlowMoMaster [{plan.task_id}] — {len(plan.candidates)} candidate(s) "
        f"(target_fps={plan.target_fps:.1f})"
    )
    for idx, c in enumerate(plan.candidates, start=1):
        mode = "minterpolate" if c.use_minterpolate else "native-hfr"
        click.echo(
            f"  {idx}. {Path(c.source_path).name} [{c.start_sec:.2f}s–{c.end_sec:.2f}s] "
            f"score={c.slowmo_score:.2f} speed={c.recommended_speed:.2f}x ({mode})"
        )
        if filtergraph:
            click.echo(f"     -vf {master.build_preview_filtergraph(c)}")


@cli.command("build-storyline")
@click.option(
    "--clips",
    required=True,
    multiple=True,
    type=click.Path(exists=True),
    help="Video clip file or directory path (can be specified multiple times).",
)
@click.option(
    "--music", "-m", required=True, type=click.Path(exists=True), help="Path to music track."
)
@click.option("--theme", default="cinematic", show_default=True, help="Narrative theme.")
@click.option(
    "--target-duration", type=float, default=None, help="Optional target duration in seconds."
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw StorylinePlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write StorylinePlan JSON.",
)
@click.option(
    "--edl-out",
    type=click.Path(),
    default=None,
    help="Optional file path to write compiled TimelineEDL JSON.",
)
@click.option("--task-id", "-t", default="VEAS-02", show_default=True)
def build_storyline(
    clips: tuple[str, ...],
    music: str,
    theme: str,
    target_duration: float | None,
    as_json: bool,
    output: str | None,
    edl_out: str | None,
    task_id: str,
) -> None:
    """Build a 5-act narrative storyline synchronized to music drops and clip profiles."""
    from veas.creative.storyline_engine import StorylineEngine

    engine = StorylineEngine()
    plan = engine.build_storyline(
        video_paths=[Path(c) for c in clips],
        music_path=Path(music),
        theme=theme,
        task_id=task_id,
        target_duration_sec=target_duration,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if edl_out:
        edl = engine.to_edl(plan, task_id=task_id)
        edl_path = Path(edl_out)
        edl_path.parent.mkdir(parents=True, exist_ok=True)
        edl_path.write_text(edl.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"StorylinePlan [{plan.task_id}] theme='{plan.theme}' "
        f"duration={plan.total_duration_sec:.2f}s bpm={plan.music.bpm:.1f} "
        f"drop={plan.music.drop_timestamp_sec:.2f}s"
    )
    for beat in plan.beats:
        click.echo(
            f"  [{beat.act}] {beat.timeline_start_sec:.2f}s–{beat.timeline_end_sec:.2f}s "
            f"<- {Path(beat.source_path).name} ({beat.narrative_role}, {beat.speed_factor:.2f}x)"
        )


@cli.command("plan-transitions")
@click.argument("paths", nargs=-1, required=True, type=click.Path(exists=True))
@click.option(
    "--enabled/--disabled", default=False, show_default=True, help="Opt-in gate for transitions."
)
@click.option(
    "--editorial",
    type=click.Choice(["auto", "uniform"]),
    default="uniform",
    show_default=True,
    help="Editorial cut-boundary mode: uniform transitions or auto editorial classification.",
)
@click.option(
    "--backend",
    type=click.Choice(["auto", "ffmpeg", "moderngl", "opencv"]),
    default="auto",
    show_default=True,
    help="Transition synthesis backend (Tier A FFmpeg or optional Tier B ModernGL/OpenCV).",
)
@click.option("--preset", default="dissolve", show_default=True, help="Curated xfade preset name.")
@click.option(
    "--duration", type=float, default=None, help="Optional transition duration in seconds."
)
@click.option(
    "--beats",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with beat timestamps.",
)
@click.option(
    "--sfx/--no-sfx",
    default=False,
    show_default=True,
    help="Opt-in transition SFX synthesis/mixing.",
)
@click.option(
    "--sfx-preset",
    type=click.Choice(
        ["none", "whoosh_soft", "whoosh_whip", "riser", "impact_sub", "flare_shimmer"]
    ),
    default=None,
    help="Optional transition SFX preset.",
)
@click.option(
    "--sfx-path", type=click.Path(exists=True), default=None, help="Optional local SFX audio file."
)
@click.option(
    "--sfx-gain-db", type=float, default=-6.0, show_default=True, help="Transition SFX gain in dB."
)
@click.option(
    "--flare-asset",
    type=click.Path(exists=True),
    default=None,
    help="Optional light-leak overlay clip for flare_leak.",
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw TransitionPlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write TransitionPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-03", show_default=True)
def plan_transitions(
    paths: tuple[str, ...],
    enabled: bool,
    editorial: str,
    backend: str,
    preset: str,
    duration: float | None,
    beats: str | None,
    sfx: bool,
    sfx_preset: str | None,
    sfx_path: str | None,
    sfx_gain_db: float,
    flare_asset: str | None,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Plan opt-in beat-aware xfade/acrossfade transitions across video clips."""
    from veas.creative.crop_analyzer import CropAnalyzer
    from veas.creative.transitions_engine import TRANSITION_PRESETS, TransitionsEngine
    from veas.models.edl import VideoSegment

    if preset not in TRANSITION_PRESETS:
        raise click.ClickException(
            f"Unknown transition preset '{preset}'. Available: {', '.join(TRANSITION_PRESETS)}"
        )

    backend_map = {
        "auto": "auto",
        "ffmpeg": "ffmpeg_custom",
        "moderngl": "moderngl_glsl",
        "opencv": "opencv_flow",
    }
    resolved_backend = backend_map[backend]

    probe_helper = CropAnalyzer()
    segments: list[VideoSegment] = []
    for idx, raw_path in enumerate(paths):
        p = Path(raw_path)
        _w, _h, dur = probe_helper._probe_dimensions(p)
        segments.append(
            VideoSegment(
                segment_id=f"seg_{idx:02d}",
                source_path=p,
                in_point_sec=0.0,
                out_point_sec=max(0.5, dur),
            )
        )

    beat_times: list[float] | None = None
    if beats:
        beat_data = json.loads(Path(beats).read_text(encoding="utf-8"))
        if isinstance(beat_data, dict):
            beat_times = [float(x) for x in beat_data.get("beat_times", [])]
        elif isinstance(beat_data, list):
            beat_times = [float(x) for x in beat_data]

    engine = TransitionsEngine()
    plan = engine.plan_transitions(
        segments,
        enabled=enabled,
        editorial_mode=editorial,  # type: ignore[arg-type]
        backend=resolved_backend,  # type: ignore[arg-type]
        preset=preset,  # type: ignore[arg-type]
        duration_sec=duration,
        beat_times=beat_times,
        sfx_enabled=sfx,
        sfx_preset=sfx_preset,  # type: ignore[arg-type]
        sfx_source_path=Path(sfx_path) if sfx_path else None,
        sfx_gain_db=sfx_gain_db,
        flare_asset_path=Path(flare_asset) if flare_asset else None,
        task_id=task_id,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"TransitionPlan [{plan.task_id}] enabled={plan.enabled} "
        f"directives={len(plan.directives)} overlap={plan.total_overlap_sec:.2f}s "
        f"effective_duration={plan.effective_duration_sec:.2f}s"
    )


@cli.command("decide-transitions")
@click.argument("paths", nargs=-1, required=True, type=click.Path(exists=True))
@click.option(
    "--enabled/--disabled",
    default=False,
    show_default=True,
    help="Opt-in gate for editorial transitions.",
)
@click.option(
    "--editorial",
    type=click.Choice(["auto", "uniform"]),
    default="auto",
    show_default=True,
    help="Editorial cut-boundary mode.",
)
@click.option(
    "--backend",
    type=click.Choice(["auto", "ffmpeg", "moderngl", "opencv"]),
    default="auto",
    show_default=True,
    help="Transition synthesis backend.",
)
@click.option(
    "--beats",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with beat timestamps/energies.",
)
@click.option(
    "--scene-deltas",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with per-boundary scene deltas.",
)
@click.option(
    "--speech",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with speech [start, end] intervals.",
)
@click.option(
    "--sfx/--no-sfx",
    default=False,
    show_default=True,
    help="Opt-in transition SFX synthesis/mixing.",
)
@click.option(
    "--sfx-preset",
    type=click.Choice(
        ["none", "whoosh_soft", "whoosh_whip", "riser", "impact_sub", "flare_shimmer"]
    ),
    default=None,
    help="Optional transition SFX preset.",
)
@click.option(
    "--sfx-path", type=click.Path(exists=True), default=None, help="Optional local SFX audio file."
)
@click.option(
    "--sfx-gain-db", type=float, default=-6.0, show_default=True, help="Transition SFX gain in dB."
)
@click.option(
    "--flare-asset",
    type=click.Path(exists=True),
    default=None,
    help="Optional light-leak overlay clip.",
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw TransitionPlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write TransitionPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-04", show_default=True)
def decide_transitions(
    paths: tuple[str, ...],
    enabled: bool,
    editorial: str,
    backend: str,
    beats: str | None,
    scene_deltas: str | None,
    speech: str | None,
    sfx: bool,
    sfx_preset: str | None,
    sfx_path: str | None,
    sfx_gain_db: float,
    flare_asset: str | None,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Classify cut boundaries into hard cuts, J/L split-edits, and stylized transitions."""
    from veas.creative.crop_analyzer import CropAnalyzer
    from veas.creative.transition_decider import TransitionDecider
    from veas.models.edl import VideoSegment

    backend_map = {
        "auto": "auto",
        "ffmpeg": "ffmpeg_custom",
        "moderngl": "moderngl_glsl",
        "opencv": "opencv_flow",
    }
    resolved_backend = backend_map[backend]

    probe_helper = CropAnalyzer()
    segments: list[VideoSegment] = []
    for idx, raw_path in enumerate(paths):
        p = Path(raw_path)
        _w, _h, dur = probe_helper._probe_dimensions(p)
        segments.append(
            VideoSegment(
                segment_id=f"seg_{idx:02d}",
                source_path=p,
                in_point_sec=0.0,
                out_point_sec=max(0.5, dur),
            )
        )

    beat_times: list[float] | None = None
    beat_energies: list[float] | None = None
    if beats:
        beat_data = json.loads(Path(beats).read_text(encoding="utf-8"))
        if isinstance(beat_data, dict):
            beat_times = [float(x) for x in beat_data.get("beat_times", [])]
            if "beat_energies" in beat_data:
                beat_energies = [float(x) for x in beat_data["beat_energies"]]
        elif isinstance(beat_data, list):
            beat_times = [float(x) for x in beat_data]

    parsed_deltas: list[float] | None = None
    if scene_deltas:
        delta_data = json.loads(Path(scene_deltas).read_text(encoding="utf-8"))
        if isinstance(delta_data, list):
            parsed_deltas = [float(x) for x in delta_data]

    parsed_speech: list[tuple[float, float]] | None = None
    if speech:
        speech_data = json.loads(Path(speech).read_text(encoding="utf-8"))
        if isinstance(speech_data, list):
            parsed_speech = [(float(pair[0]), float(pair[1])) for pair in speech_data]

    decider = TransitionDecider()
    plan = decider.decide_transitions(
        segments,
        enabled=enabled,
        editorial_mode=editorial,  # type: ignore[arg-type]
        backend=resolved_backend,  # type: ignore[arg-type]
        beat_times=beat_times,
        beat_energies=beat_energies,
        scene_deltas=parsed_deltas,
        speech_intervals=parsed_speech,
        sfx_enabled=sfx,
        sfx_preset=sfx_preset,  # type: ignore[arg-type]
        sfx_source_path=Path(sfx_path) if sfx_path else None,
        sfx_gain_db=sfx_gain_db,
        flare_asset_path=Path(flare_asset) if flare_asset else None,
        task_id=task_id,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"TransitionPlan [{plan.task_id}] mode={plan.editorial_mode} enabled={plan.enabled} "
        f"hard_cuts={plan.hard_cut_count} split_edits={plan.split_edit_count} "
        f"transitions={plan.transition_count} effective_duration={plan.effective_duration_sec:.2f}s"
    )
    for d in plan.directives:
        click.echo(
            f"  {d.from_segment_id} -> {d.to_segment_id} | {d.preset} "
            f"dur={d.duration_sec:.3f}s offset={d.offset_sec:.3f}s beat_snapped={d.beat_snapped}"
        )


@cli.command("fetch-sfx")
@click.argument("query")
@click.option(
    "--cache-dir",
    type=click.Path(),
    default=None,
    help="Cache directory for downloaded CC0/PDM SFX (default: .veas/sfx_cache).",
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit result metadata as JSON."
)
def fetch_sfx(query: str, cache_dir: str | None, as_json: bool) -> None:
    """Download and cache a CC0/PDM transition sound effect from Openverse."""
    from veas.creative.sfx_fetcher import OpenverseSfxClient, OpenverseSfxError

    client = OpenverseSfxClient()
    try:
        result = client.fetch_to_cache(
            query,
            cache_dir=Path(cache_dir) if cache_dir else None,
        )
    except OpenverseSfxError as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(result.model_dump_json(indent=2))
        return

    click.echo(f"Cached [{result.license.upper()}] '{result.title}' -> {result.local_path}")


@cli.command("plan-effects")
@click.option("--effect", "-e", "effects", multiple=True, help="Effect preset name (repeatable).")
@click.option(
    "--enabled/--disabled", default=None, help="Opt-in gate (auto-enabled if --effect is passed)."
)
@click.option(
    "--intensity",
    type=float,
    default=0.5,
    show_default=True,
    help="Default effect intensity [0.0-1.0].",
)
@click.option(
    "--beats",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with beat timestamps.",
)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw EffectsPlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write EffectsPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-03", show_default=True)
def plan_effects(
    effects: tuple[str, ...],
    enabled: bool | None,
    intensity: float,
    beats: str | None,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Plan opt-in pure-FFmpeg visual finishing and motion effects."""
    from veas.creative.effects_engine import EFFECT_PRESETS, EffectsEngine

    for eff in effects:
        if eff not in EFFECT_PRESETS:
            raise click.ClickException(
                f"Unknown effect preset '{eff}'. Available: {', '.join(EFFECT_PRESETS)}"
            )

    resolved_enabled = bool(effects) if enabled is None else enabled
    beat_times: list[float] | None = None
    if beats:
        beat_data = json.loads(Path(beats).read_text(encoding="utf-8"))
        if isinstance(beat_data, dict):
            beat_times = [float(x) for x in beat_data.get("beat_times", [])]
        elif isinstance(beat_data, list):
            beat_times = [float(x) for x in beat_data]

    engine = EffectsEngine()
    intensities = {eff: intensity for eff in effects}
    plan = engine.plan_effects(
        list(effects),  # type: ignore[arg-type]
        enabled=resolved_enabled,
        intensities=intensities,
        beat_times=beat_times,
        task_id=task_id,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"EffectsPlan [{plan.task_id}] enabled={plan.enabled} directives={len(plan.directives)}"
    )
    for d in plan.directives:
        click.echo(
            f"  [{d.scope}] {d.preset} intensity={d.intensity:.2f} -> "
            f"{engine.build_effect_filter(d)}"
        )


@cli.command("analyze-crop")
@click.argument("input_path", type=click.Path(exists=True))
@click.option(
    "--target-ar",
    default="9:16",
    show_default=True,
    help="Target aspect ratio (e.g. 9:16, 4:5, 1:1, 16:9).",
)
@click.option(
    "--tolerance",
    type=float,
    default=0.02,
    show_default=True,
    help="Relative aspect-ratio tolerance.",
)
@click.option(
    "--sample-fps", type=float, default=2.0, show_default=True, help="Frame sampling rate in FPS."
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Emit raw CropAnalysisResult JSON to stdout.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write CropAnalysisResult JSON.",
)
def analyze_crop(
    input_path: str,
    target_ar: str,
    tolerance: float,
    sample_fps: float,
    as_json: bool,
    output: str | None,
) -> None:
    """Conditionally analyze aspect ratio and subject focus for smart reframing."""
    from veas.creative.crop_analyzer import CropAnalyzer

    analyzer = CropAnalyzer()
    result = analyzer.analyze_crop(
        Path(input_path),
        target_aspect_ratio=target_ar,
        tolerance=tolerance,
        sample_fps=sample_fps,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(result.model_dump_json(indent=2))
        return

    click.echo(
        f"CropAnalysis [{Path(result.source_path).name}] "
        f"{result.source_width}x{result.source_height} -> {result.target_aspect_ratio} | "
        f"crop_required={result.crop_required} mode={result.mode} "
        f"window=({result.window.x},{result.window.y},{result.window.width}x{result.window.height})"
    )
    if result.ffmpeg_filter:
        click.echo(f"  filter: {result.ffmpeg_filter}")


@cli.command("plan-photos")
@click.argument("photo_paths", nargs=-1, required=False, type=click.Path(exists=False))
@click.option(
    "--enabled/--disabled",
    default=None,
    help="Opt-in gate (auto-enabled when photo paths are passed).",
)
@click.option(
    "--motion",
    type=click.Choice(
        ["zoom_in", "zoom_out", "pan_left", "pan_right", "static_clean"], case_sensitive=False
    ),
    default="zoom_in",
    show_default=True,
    help="Ken Burns / motion preset.",
)
@click.option(
    "--framing",
    type=click.Choice(["blur_pillarbox", "crop_fill"], case_sensitive=False),
    default="blur_pillarbox",
    show_default=True,
    help="Aspect-ratio framing mode.",
)
@click.option(
    "--duration",
    type=float,
    default=4.0,
    show_default=True,
    help="Default duration per photo in seconds.",
)
@click.option(
    "--beats",
    type=click.Path(exists=True),
    default=None,
    help="Optional JSON file with beat timestamps.",
)
@click.option("--bpm", type=float, default=None, help="Optional BPM for beat-aligned durations.")
@click.option(
    "--width", type=int, default=1920, show_default=True, help="Target video width (even)."
)
@click.option(
    "--height", type=int, default=1080, show_default=True, help="Target video height (even)."
)
@click.option("--fps", type=float, default=30.0, show_default=True, help="Target frame rate.")
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw PhotoPlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write PhotoPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-04", show_default=True)
def plan_photos(
    photo_paths: tuple[str, ...],
    enabled: bool | None,
    motion: str,
    framing: str,
    duration: float,
    beats: str | None,
    bpm: float | None,
    width: int,
    height: int,
    fps: float,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Plan opt-in still-photo animation and aspect-ratio framing segments."""
    from veas.creative.photo_engine import PhotoToVideoEngine

    resolved_enabled = bool(photo_paths) if enabled is None else enabled
    beat_times: list[float] | None = None
    if beats:
        beat_data = json.loads(Path(beats).read_text(encoding="utf-8"))
        if isinstance(beat_data, dict):
            beat_times = [float(x) for x in beat_data.get("beat_times", [])]
        elif isinstance(beat_data, list):
            beat_times = [float(x) for x in beat_data]

    engine = PhotoToVideoEngine()
    plan = engine.plan_photos(
        [Path(p) for p in photo_paths],
        enabled=resolved_enabled,
        motion_preset=motion.lower(),  # type: ignore[arg-type]
        framing_mode=framing.lower(),  # type: ignore[arg-type]
        default_duration_sec=duration,
        beat_times=beat_times,
        bpm=bpm,
        target_width=width,
        target_height=height,
        target_fps=fps,
        task_id=task_id,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"PhotoPlan [{plan.task_id}] enabled={plan.enabled} "
        f"directives={len(plan.directives)} total_duration={plan.total_duration_sec:.2f}s"
    )
    for d in plan.directives:
        click.echo(
            f"  {d.segment_id}: {Path(d.source_path).name} | {d.motion_preset} | "
            f"{d.framing_mode} | dur={d.duration_sec:.2f}s beat_snapped={d.beat_snapped}"
        )


@cli.command("plan-overlays")
@click.option(
    "--enabled/--disabled",
    default=None,
    help="Opt-in gate (auto-enabled if any overlay is passed).",
)
@click.option(
    "--pip", multiple=True, type=click.Path(), help="Picture-in-Picture overlay media path."
)
@click.option(
    "--watermark",
    "--logo",
    "watermarks",
    multiple=True,
    type=click.Path(),
    help="Watermark/logo image path.",
)
@click.option("--lower-third", multiple=True, type=str, help="Lower-third text caption.")
@click.option(
    "--blend-fx", multiple=True, type=click.Path(), help="Blend-mode texture/light-leak media path."
)
@click.option(
    "--position",
    type=click.Choice(
        ["top_left", "top_right", "bottom_left", "bottom_right", "center"], case_sensitive=False
    ),
    default="bottom_right",
    show_default=True,
)
@click.option("--opacity", type=float, default=1.0, show_default=True)
@click.option(
    "--blend-mode",
    type=click.Choice(["screen", "overlay", "lighten", "add", "multiply"], case_sensitive=False),
    default="screen",
    show_default=True,
)
@click.option("--start", type=float, default=0.0, show_default=True)
@click.option("--end", type=float, default=None)
@click.option(
    "--json", "as_json", is_flag=True, default=False, help="Emit raw OverlayPlan JSON to stdout."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write OverlayPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-04", show_default=True)
def plan_overlays(
    enabled: bool | None,
    pip: tuple[str, ...],
    watermarks: tuple[str, ...],
    lower_third: tuple[str, ...],
    blend_fx: tuple[str, ...],
    position: str,
    opacity: float,
    blend_mode: str,
    start: float,
    end: float | None,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Plan opt-in PiP, watermark, timed lower-third, and blend-mode overlays."""
    from veas.creative.overlay_engine import OverlayEngine
    from veas.models.creative import OverlayDirective

    directives: list[OverlayDirective] = []
    for idx, p in enumerate(blend_fx):
        directives.append(
            OverlayDirective(
                overlay_id=f"fx_{idx:02d}",
                overlay_type="blend_fx",
                source_path=p,
                blend_mode=blend_mode.lower(),  # type: ignore[arg-type]
                opacity=opacity,
                start_sec=start,
                end_sec=end,
            )
        )
    for idx, p in enumerate(pip):
        directives.append(
            OverlayDirective(
                overlay_id=f"pip_{idx:02d}",
                overlay_type="pip",
                source_path=p,
                position=position.lower(),  # type: ignore[arg-type]
                start_sec=start,
                end_sec=end,
            )
        )
    for idx, txt in enumerate(lower_third):
        directives.append(
            OverlayDirective(
                overlay_id=f"l3_{idx:02d}",
                overlay_type="lower_third",
                text=txt,
                position="bottom_left",
                start_sec=start,
                end_sec=end,
            )
        )
    for idx, p in enumerate(watermarks):
        directives.append(
            OverlayDirective(
                overlay_id=f"wm_{idx:02d}",
                overlay_type="watermark",
                source_path=p,
                position=position.lower(),  # type: ignore[arg-type]
                opacity=opacity,
                start_sec=start,
                end_sec=end,
            )
        )

    resolved_enabled = bool(directives) if enabled is None else enabled
    engine = OverlayEngine()
    plan = engine.plan_overlays(directives, enabled=resolved_enabled, task_id=task_id)

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(
        f"OverlayPlan [{plan.task_id}] enabled={plan.enabled} directives={len(plan.directives)}"
    )
    for idx, d in enumerate(plan.directives):
        filt = engine.build_overlay_filter(
            d,
            base_label="vbase",
            overlay_input_idx=idx + 1 if d.source_path else None,
            out_label=f"vov_{idx}",
        )
        click.echo(f"  [{d.overlay_type}] {d.overlay_id} -> {filt}")


@cli.command("master-plan")
@click.option(
    "--profile",
    "--preset",
    "preset",
    type=click.Choice(
        ["social_1080p", "web_4k", "cinema_master", "prores_hq"], case_sensitive=False
    ),
    default="social_1080p",
    show_default=True,
    help="Mastering output preset.",
)
@click.option(
    "--lufs", type=float, default=None, help="Override target integrated loudness (LUFS)."
)
@click.option("--sharpen/--no-sharpen", default=True, show_default=True)
@click.option("--cas/--unsharp", "use_cas", default=True, show_default=True)
@click.option("--width", type=int, default=1920, show_default=True)
@click.option("--height", type=int, default=1080, show_default=True)
@click.option("--fps", type=float, default=30.0, show_default=True)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Emit raw ProductionMasterPlan JSON to stdout.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Optional file path to write ProductionMasterPlan JSON.",
)
@click.option("--task-id", "-t", default="VEAS-04", show_default=True)
def master_plan(
    preset: str,
    lufs: float | None,
    sharpen: bool,
    use_cas: bool,
    width: int,
    height: int,
    fps: float,
    as_json: bool,
    output: str | None,
    task_id: str,
) -> None:
    """Build a ProductionMasterPlan and run pre-delivery quality gates."""
    from veas.creative.production_master import ProductionMaster
    from veas.models.edl import TimelineEDL, VideoSegment

    synthetic_edl = TimelineEDL(
        task_id=task_id,
        target_width=width,
        target_height=height,
        target_fps=fps,
        segments=[
            VideoSegment(
                segment_id="master_check",
                source_path=Path("input.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
            )
        ],
    )
    master = ProductionMaster()
    plan = master.build_master_plan(
        preset_name=preset.lower(),  # type: ignore[arg-type]
        target_lufs=lufs,
        sharpen=sharpen,
        use_cas=use_cas,
        edl=synthetic_edl,
        task_id=task_id,
    )

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        click.echo(plan.model_dump_json(indent=2))
        return

    click.echo(f"ProductionMasterPlan [{plan.task_id}] preset={plan.preset} passed={plan.passed}")
    click.echo(f"  vf: {plan.video_filter_chain}")
    click.echo(f"  af: {plan.audio_filter_chain}")
    click.echo(f"  args: {' '.join(plan.ffmpeg_encode_args)}")
    for chk in plan.audit_checks:
        click.echo(f"  [{chk.status}] {chk.check_name}: {chk.detail}")


def main():
    cli()


if __name__ == "__main__":
    main()
