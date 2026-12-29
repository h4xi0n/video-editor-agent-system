"""Unit tests for stream-copy, frame-accurate concat, color grading, ducking, and subtitle filtergraphs."""

from pathlib import Path

from veas.engine.filtergraph import (
    build_atempo_chain,
    compile_timeline_filtergraph,
    compile_vertical_reframe,
)
from veas.models.edl import (
    AudioBed,
    ColorGradeSpec,
    ExecutionMode,
    SubtitleSpec,
    TimelineEDL,
    VideoSegment,
)


def test_compile_stream_copy(tmp_path):
    """Scenario 24: Pure cuts without filters compile to lossless stream-copy -c copy."""
    edl = TimelineEDL(
        task_id="STREAM-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=5.0,
                out_point_sec=15.0,
                execution_mode=ExecutionMode.STREAM_COPY,
            )
        ],
    )
    cmd, script_path = compile_timeline_filtergraph(edl, tmp_path)
    assert script_path is None
    assert "-c" in cmd
    assert "copy" in cmd
    assert "-filter_complex" not in cmd


def test_compile_frame_accurate_concat(tmp_path):
    """Scenario 25: Compile frame-accurate multi-segment concat with trim, setpts, and concat filter."""
    edl = TimelineEDL(
        task_id="CONCAT-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip1.mp4"),
                in_point_sec=1.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            ),
            VideoSegment(
                segment_id="seg_02",
                source_path=Path("clip2.mp4"),
                in_point_sec=2.0,
                out_point_sec=8.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            ),
        ],
    )
    cmd, script_path = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "trim=start=1.000:end=5.000" in cmd_str
    assert "setpts=PTS-STARTPTS[v0]" in cmd_str
    assert "concat=n=2:v=1:a=1[vconcat][aconcat]" in cmd_str
    assert "-map [vconcat]" in cmd_str
    assert "-map [aconcat]" in cmd_str


def test_compile_color_grade(tmp_path):
    """Scenario 26: Compile color grading chain with escaped Windows LUT path and eq filter."""
    edl = TimelineEDL(
        task_id="COLOR-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(
            lut_path=Path(r"C:\assets\grades\filmic.cube"),
            contrast=1.15,
            brightness=0.05,
            saturation=1.10,
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert r"lut3d=file=C\:/assets/grades/filmic.cube" in cmd_str
    assert "eq=contrast=1.15:brightness=0.05:saturation=1.10" in cmd_str
    assert "-map [vcolor]" in cmd_str


def test_compile_sidechain_ducking(tmp_path):
    """Scenario 27: Compile dynamic sidechain ducking filter chain."""
    edl = TimelineEDL(
        task_id="DUCK-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=10.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        audio_bed=AudioBed(
            source_path=Path("music.mp3"),
            base_volume_db=-18.0,
            ducking_enabled=True,
            ducking_attack_ms=50,
            ducking_release_ms=350,
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "volume=-18.0dB[m_att]" in cmd_str
    assert "sidechaincompress=" in cmd_str
    assert "attack=50:release=350" in cmd_str
    assert "amix=inputs=2:duration=first" in cmd_str
    assert "loudnorm=I=-14.0:TP=-1.0[a_out]" in cmd_str
    assert "-map [a_out]" in cmd_str


def test_compile_subtitles(tmp_path):
    """Scenario 28: Compile subtitle burn-in with custom styles."""
    edl = TimelineEDL(
        task_id="SUBS-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        subtitles=SubtitleSpec(
            transcript_path=Path(r"C:\captions\sub.srt"),
            burn_in=True,
            font_size=28,
            primary_color_hex="&H0000FFFF",
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "subtitles=" in cmd_str
    assert "FontSize=28" in cmd_str
    assert "PrimaryColour=&H0000FFFF" in cmd_str
    assert "-map [vsub]" in cmd_str


def test_compile_vertical_reframe():
    """Scenario 29: Compile vertical reframe: 16:9 input cropped and scaled to 9:16 vertical render."""
    in_file = Path("master_16x9.mp4")
    out_file = Path("vertical_9x16.mp4")
    cmd = compile_vertical_reframe(in_file, out_file, target_width=1080, target_height=1920)
    cmd_str = " ".join(cmd)
    assert "crop=ih*9/16:ih:(iw-ih*9/16)/2:0,scale=1080:1920" in cmd_str
    assert str(out_file) in cmd_str


def test_filtergraph_script_offload(tmp_path):
    """Scenario 30: Large filtergraph > 4,000 characters automatically offloaded to -filter_complex_script."""
    # Create an EDL with 100 segments to exceed 4,000 characters
    segs = [
        VideoSegment(
            segment_id=f"seg_{i}",
            source_path=Path("clip.mp4"),
            in_point_sec=float(i),
            out_point_sec=float(i + 1),
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        )
        for i in range(70)
    ]
    edl = TimelineEDL(task_id="LONG-FILTER", segments=segs)
    cmd, script_path = compile_timeline_filtergraph(edl, tmp_path)

    assert script_path is not None
    assert script_path.exists()
    assert "-filter_complex_script" in cmd
    assert str(script_path) in cmd


def test_build_atempo_chain_bounds():
    """VEAS-02: atempo stages are chained within FFmpeg [0.5, 2.0] limits."""
    assert build_atempo_chain(1.0) == ""
    assert build_atempo_chain(0.5) == "atempo=0.50"
    assert build_atempo_chain(0.25) == "atempo=0.50,atempo=0.50"
    assert build_atempo_chain(4.0) == "atempo=2.00,atempo=2.00"

    chain_04 = build_atempo_chain(0.4)
    stages = [float(p.split("=")[1]) for p in chain_04.split(",")]
    assert all(0.5 <= s <= 2.0 for s in stages)
    prod = 1.0
    for s in stages:
        prod *= s
    assert abs(prod - 0.4) < 1e-2


def test_compile_slowmo_minterpolate_and_audio_modes(tmp_path):
    """VEAS-02: minterpolate, chained atempo, and mute/ambient_dip audio modes compile cleanly."""
    edl = TimelineEDL(
        task_id="SLOWMO-FG",
        target_fps=24.0,
        segments=[
            VideoSegment(
                segment_id="seg_minterp",
                source_path=Path("clip30.mp4"),
                in_point_sec=1.0,
                out_point_sec=4.0,
                speed_factor=0.25,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
                slowmo_interpolation="minterpolate",
                audio_mode="keep",
            ),
            VideoSegment(
                segment_id="seg_mute",
                source_path=Path("clip120.mp4"),
                in_point_sec=2.0,
                out_point_sec=5.0,
                speed_factor=0.5,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
                slowmo_interpolation="none",
                audio_mode="mute",
            ),
        ],
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "minterpolate=fps=24.0:mi_mode=mci" in cmd_str
    assert "setpts=4.0000*(PTS-STARTPTS)" in cmd_str
    assert "atempo=0.50,atempo=0.50" in cmd_str
    assert "afade=t=out:d=0.15,volume=0" in cmd_str


def test_compile_xfade_transitions(tmp_path):
    """VEAS-03: Active TransitionPlan emits normalized streams, xfade, and acrossfade."""
    import pytest

    from veas.creative.transitions_engine import TransitionsEngine

    segs = [
        VideoSegment(
            segment_id="seg_01",
            source_path=Path("clip1.mp4"),
            in_point_sec=0.0,
            out_point_sec=4.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        ),
        VideoSegment(
            segment_id="seg_02",
            source_path=Path("clip2.mp4"),
            in_point_sec=0.0,
            out_point_sec=5.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        ),
    ]
    plan = TransitionsEngine().plan_transitions(
        segs, enabled=True, preset="dissolve", duration_sec=0.5
    )
    edl = TimelineEDL(task_id="XFADE-01", segments=segs, transition_plan=plan)
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "setsar=1,format=yuv420p,settb=AVTB" in cmd_str
    assert "xfade=transition=dissolve:duration=0.500:offset=3.500" in cmd_str
    assert "acrossfade=d=0.500:c1=tri:c2=tri" in cmd_str
    assert "concat=n=" not in cmd_str

    # STREAM_COPY must be rejected when active transition_plan is set
    with pytest.raises(ValueError, match="STREAM_COPY"):
        TimelineEDL(
            task_id="XFADE-ERR",
            segments=[
                VideoSegment(
                    segment_id="s1",
                    source_path=Path("a.mp4"),
                    in_point_sec=0.0,
                    out_point_sec=4.0,
                    execution_mode=ExecutionMode.STREAM_COPY,
                ),
                VideoSegment(
                    segment_id="s2",
                    source_path=Path("b.mp4"),
                    in_point_sec=0.0,
                    out_point_sec=4.0,
                    execution_mode=ExecutionMode.STREAM_COPY,
                ),
            ],
            transition_plan=plan,
        )


def test_compile_transitions_disabled_preserves_concat(tmp_path):
    """VEAS-03: Disabled TransitionPlan preserves standard concat and STREAM_COPY."""
    from veas.creative.transitions_engine import TransitionsEngine

    segs = [
        VideoSegment(
            segment_id="seg_01",
            source_path=Path("clip1.mp4"),
            in_point_sec=0.0,
            out_point_sec=4.0,
            execution_mode=ExecutionMode.STREAM_COPY,
        ),
        VideoSegment(
            segment_id="seg_02",
            source_path=Path("clip2.mp4"),
            in_point_sec=0.0,
            out_point_sec=5.0,
            execution_mode=ExecutionMode.STREAM_COPY,
        ),
    ]
    plan = TransitionsEngine().plan_transitions(segs, enabled=False)
    edl = TimelineEDL(task_id="NO-XFADE", segments=segs, transition_plan=plan)
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    assert "-c" in cmd
    assert "copy" in cmd


def test_compile_cinematic_effects_chain(tmp_path):
    """VEAS-03: Active EffectsPlan places per_segment effects in [vi] and global effects post-color."""
    from veas.creative.effects_engine import EffectsEngine

    fx_plan = EffectsEngine().plan_effects(
        ["ken_burns", "film_grain", "vignette"],
        enabled=True,
    )
    edl = TimelineEDL(
        task_id="FX-01",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(contrast=1.1),
        effects_plan=fx_plan,
        subtitles=SubtitleSpec(transcript_path=Path("subs.srt"), burn_in=True),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "scale=iw*1.175:-1" in cmd_str
    assert "noise=alls=13:allf=t+u" in cmd_str
    assert "vignette=angle=" in cmd_str
    assert cmd_str.index("[vcolor]") < cmd_str.index("[vfx]") < cmd_str.index("[vsub]")


def test_compile_smart_crop_integration(tmp_path):
    """VEAS-03: compile_vertical_reframe respects CropAnalysisResult crop_required gate."""
    from veas.models.creative import CropAnalysisResult, CropWindow

    noop = CropAnalysisResult(
        source_path="in.mp4",
        source_width=1920,
        source_height=1080,
        target_aspect_ratio="16:9",
        crop_required=False,
        mode="identity",
        window=CropWindow(x=0, y=0, width=1920, height=1080),
        ffmpeg_filter=None,
    )
    cmd_noop = " ".join(
        compile_vertical_reframe(Path("in.mp4"), Path("out.mp4"), 1920, 1080, crop_result=noop)
    )
    assert "crop=" not in cmd_noop
    assert "scale=1920:1080" in cmd_noop

    active = CropAnalysisResult(
        source_path="in.mp4",
        source_width=1920,
        source_height=1080,
        target_aspect_ratio="9:16",
        crop_required=True,
        mode="static",
        window=CropWindow(x=800, y=0, width=608, height=1080),
        ffmpeg_filter="crop=608:1080:800:0",
    )
    cmd_active = " ".join(
        compile_vertical_reframe(Path("in.mp4"), Path("out.mp4"), 1080, 1920, crop_result=active)
    )
    assert "crop=608:1080:800:0,scale=1080:1920" in cmd_active


def test_long_beat_flash_triggers_script_offload(tmp_path):
    """VEAS-03: beat_flash with 120+ beats (> 4,000 chars) offloads to -filter_complex_script."""
    from veas.creative.effects_engine import EffectsEngine

    beats = [round(0.5 * i, 3) for i in range(130)]
    fx_plan = EffectsEngine().plan_effects(["beat_flash"], enabled=True, beat_times=beats)
    edl = TimelineEDL(
        task_id="LONG-BEAT-FLASH",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=65.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        effects_plan=fx_plan,
    )
    cmd, script_path = compile_timeline_filtergraph(edl, tmp_path)
    assert script_path is not None
    assert script_path.exists()
    assert "-filter_complex_script" in cmd


def test_compile_veas04_photo_overlay_master_and_stream_copy_guards(tmp_path):
    """VEAS-04: PhotoPlan, OverlayPlan (post-color, pre-subtitles), and ProductionMasterPlan integration."""
    import pytest

    from veas.creative.overlay_engine import OverlayEngine
    from veas.creative.photo_engine import PhotoToVideoEngine
    from veas.creative.production_master import ProductionMaster
    from veas.models.creative import OverlayDirective

    photo_plan = PhotoToVideoEngine().plan_photos(
        ["still.jpg"], enabled=True, motion_preset="zoom_in", framing_mode="blur_pillarbox"
    )
    overlay_plan = OverlayEngine().plan_overlays(
        [
            OverlayDirective(
                overlay_id="wm",
                overlay_type="watermark",
                source_path="logo.png",
                opacity=0.4,
            )
        ],
        enabled=True,
    )
    master_plan = ProductionMaster().build_master_plan("social_1080p")

    edl = TimelineEDL(
        task_id="VEAS04-FG",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        audio_bed=AudioBed(source_path=Path("music.mp3"), ducking_enabled=True),
        color_grade=ColorGradeSpec(contrast=1.1),
        subtitles=SubtitleSpec(transcript_path=Path("subs.srt"), burn_in=True),
        photo_plan=photo_plan,
        overlay_plan=overlay_plan,
        production_master_plan=master_plan,
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)

    # Photo input + anullsrc + concat n=2
    assert "-loop 1 -t 4.000 -i still.jpg" in cmd_str
    assert "anullsrc=channel_layout=stereo" in cmd_str
    assert "concat=n=2:v=1:a=1[vconcat][aconcat]" in cmd_str

    # Overlay placed post-color and pre-subtitles
    assert cmd_str.index("[vcolor]") < cmd_str.index("[vov]") < cmd_str.index("[vsub]")

    # Production master video/audio + no duplicate loudnorm
    assert "[vmaster]" in cmd_str
    assert "[a_master]" in cmd_str
    assert cmd_str.count("loudnorm=") == 1
    assert "-c:v libx264" in cmd_str

    # STREAM_COPY must be rejected when any VEAS-04 plan is active
    sc_seg = VideoSegment(
        segment_id="sc",
        source_path=Path("clip.mp4"),
        in_point_sec=0.0,
        out_point_sec=5.0,
        execution_mode=ExecutionMode.STREAM_COPY,
    )
    for kwargs in (
        {"photo_plan": photo_plan},
        {"overlay_plan": overlay_plan},
        {"production_master_plan": master_plan},
    ):
        with pytest.raises(ValueError, match="STREAM_COPY"):
            TimelineEDL(task_id="ERR-SC", segments=[sc_seg], **kwargs)

    # Disabled plans preserve STREAM_COPY
    disabled_edl = TimelineEDL(
        task_id="OK-SC",
        segments=[sc_seg],
        photo_plan=PhotoToVideoEngine().plan_photos([], enabled=False),
        overlay_plan=OverlayEngine().plan_overlays([], enabled=False),
    )
    cmd_sc, _ = compile_timeline_filtergraph(disabled_edl, tmp_path)
    assert "-c" in cmd_sc and "copy" in cmd_sc


def test_compile_flare_leak_procedural_and_asset_mode(tmp_path):
    """VEAS-03 #6: flare_leak compiles post-xfade screen-blend (procedural & asset_path); STREAM_COPY rejected."""
    import pytest

    from veas.creative.transitions_engine import TransitionsEngine

    segs = [
        VideoSegment(
            segment_id="seg_01",
            source_path=Path("a.mp4"),
            in_point_sec=0.0,
            out_point_sec=3.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        ),
        VideoSegment(
            segment_id="seg_02",
            source_path=Path("b.mp4"),
            in_point_sec=0.0,
            out_point_sec=3.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        ),
    ]
    plan_proc = TransitionsEngine().plan_transitions(segs, enabled=True, preset="flare_leak")
    edl_proc = TimelineEDL(task_id="FLARE-PROC", segments=segs, transition_plan=plan_proc)
    cmd_proc, _ = compile_timeline_filtergraph(edl_proc, tmp_path)
    cmd_proc_str = " ".join(cmd_proc)
    assert "xfade=transition=fade" in cmd_proc_str
    assert "gblur=" in cmd_proc_str
    assert "colorbalance=" in cmd_proc_str
    assert "blend=all_mode=screen" in cmd_proc_str
    assert "between(t," in cmd_proc_str

    # asset_path mode emits scale2ref + blend
    plan_asset = TransitionsEngine().plan_transitions(
        segs,
        enabled=True,
        preset="flare_leak",
        flare_asset_path=Path("leak.mp4"),
    )
    edl_asset = TimelineEDL(task_id="FLARE-ASSET", segments=segs, transition_plan=plan_asset)
    cmd_asset, _ = compile_timeline_filtergraph(edl_asset, tmp_path)
    cmd_asset_str = " ".join(cmd_asset)
    assert "scale2ref" in cmd_asset_str
    assert "blend=all_mode=screen" in cmd_asset_str

    # STREAM_COPY rejected when transitions enabled
    sc_segs = [s.model_copy(update={"execution_mode": ExecutionMode.STREAM_COPY}) for s in segs]
    with pytest.raises(ValueError, match="STREAM_COPY"):
        TimelineEDL(task_id="FLARE-SC", segments=sc_segs, transition_plan=plan_proc)


def test_compile_transition_sfx_bus_and_loudnorm_without_audio_bed(tmp_path):
    """VEAS-03 #7 & Edge #6/#7: [a_sfx_mix] uses normalize=0, aformat, loudnorm without audio_bed, and script offload."""
    from veas.creative.transitions_engine import TransitionsEngine

    segs = [
        VideoSegment(
            segment_id=f"seg_{i:02d}",
            source_path=Path(f"clip_{i}.mp4"),
            in_point_sec=0.0,
            out_point_sec=3.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        )
        for i in range(2)
    ]
    plan = TransitionsEngine().plan_transitions(
        segs,
        enabled=True,
        preset="whip_pan",
        sfx_enabled=True,
    )
    edl = TimelineEDL(
        task_id="SFX-BUS-01",
        segments=segs,
        transition_plan=plan,
        audio_bed=None,
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "lavfi" in cmd_str
    assert "aformat=sample_rates=48000:channel_layouts=stereo" in cmd_str
    assert "amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a_sfx_mix]" in cmd_str
    assert "[a_sfx_mix]loudnorm=I=-14.0:TP=-1.0[a_out]" in cmd_str

    # Long multi-transition timeline with SFX triggers >4000 char script offload
    many_segs = [
        VideoSegment(
            segment_id=f"seg_{i:02d}",
            source_path=Path(f"clip_{i}.mp4"),
            in_point_sec=0.0,
            out_point_sec=3.0,
            execution_mode=ExecutionMode.FRAME_ACCURATE,
        )
        for i in range(16)
    ]
    long_plan = TransitionsEngine().plan_transitions(
        many_segs,
        enabled=True,
        preset="flare_leak",
        sfx_enabled=True,
    )
    long_edl = TimelineEDL(task_id="SFX-LONG", segments=many_segs, transition_plan=long_plan)
    long_cmd, script_path = compile_timeline_filtergraph(long_edl, tmp_path)
    assert script_path is not None
    assert script_path.exists()
    assert "-filter_complex_script" in long_cmd


def test_compile_mixed_transition_and_hard_cut_stream_copy(tmp_path):
    """VEAS-04 #8: hard_cut-only stays STREAM_COPY; mixed hard_cut+j_cut+l_cut+transition compiles cleanly."""
    from veas.models.creative import FlareSpec, TransitionDirective, TransitionPlan

    segs = [
        VideoSegment(
            segment_id=f"seg_{i:02d}",
            source_path=Path(f"clip_{i}.mp4"),
            in_point_sec=0.0,
            out_point_sec=4.0,
            execution_mode=ExecutionMode.STREAM_COPY,
        )
        for i in range(4)
    ]

    # 1. hard_cut-only plan preserves STREAM_COPY
    hc_plan = TransitionPlan(
        task_id="HC-COPY",
        enabled=True,
        editorial_mode="auto",
        directives=[
            TransitionDirective(
                from_segment_id=f"seg_{i:02d}",
                to_segment_id=f"seg_{i + 1:02d}",
                edit_type="hard_cut",
                duration_sec=0.0,
                offset_sec=4.0 * (i + 1),
            )
            for i in range(3)
        ],
        total_overlap_sec=0.0,
        effective_duration_sec=16.0,
    )
    hc_edl = TimelineEDL(task_id="HC-COPY", segments=segs, transition_plan=hc_plan)
    hc_cmd, _ = compile_timeline_filtergraph(hc_edl, tmp_path)
    assert "-c" in hc_cmd and "copy" in hc_cmd

    # 2. Mixed hard_cut + j_cut + l_cut + transition + flare_leak forces FRAME_ACCURATE
    mixed_plan = TransitionPlan(
        task_id="MIXED",
        enabled=True,
        editorial_mode="auto",
        directives=[
            TransitionDirective(
                from_segment_id="seg_00",
                to_segment_id="seg_01",
                edit_type="hard_cut",
                duration_sec=0.0,
                offset_sec=4.0,
            ),
            TransitionDirective(
                from_segment_id="seg_01",
                to_segment_id="seg_02",
                edit_type="j_cut",
                duration_sec=0.0,
                offset_sec=8.0,
                audio_lead_sec=0.8,
            ),
            TransitionDirective(
                from_segment_id="seg_02",
                to_segment_id="seg_03",
                edit_type="transition",
                backend="ffmpeg_custom",
                preset="luma_fade",
                duration_sec=0.5,
                offset_sec=11.5,
                flare=FlareSpec(mode="procedural", intensity=0.5),
            ),
        ],
        total_overlap_sec=0.5,
        effective_duration_sec=15.5,
    )
    mixed_segs = [
        s.model_copy(update={"execution_mode": ExecutionMode.FRAME_ACCURATE}) for s in segs
    ]
    mixed_edl = TimelineEDL(task_id="MIXED", segments=mixed_segs, transition_plan=mixed_plan)
    mixed_cmd, _ = compile_timeline_filtergraph(mixed_edl, tmp_path)
    cmd_str = " ".join(mixed_cmd)
    assert "concat=n=2:v=1:a=0" in cmd_str
    assert "acrossfade=d=0.800" in cmd_str
    assert "apad=pad_dur=0.800" in cmd_str
    assert "xfade=transition=custom:" in cmd_str
    assert "blend=all_mode=screen" in cmd_str


def test_compile_subtitles_with_fonts_dir_escapes_windows_drive_colon(tmp_path):
    """VEAS-05 #12: SubtitleSpec.fonts_dir compiles :fontsdir=<sanitized_path>."""
    edl = TimelineEDL(
        task_id="SUB-FONTSDIR",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        subtitles=SubtitleSpec(
            transcript_path=Path("subs.srt"),
            burn_in=True,
            fonts_dir=Path(r"C:\Users\demo\.veas\fonts\oss"),
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert r":fontsdir=C\:/Users/demo/.veas/fonts/oss:" in cmd_str


def test_compile_color_grade_tetrahedral_default_no_blend(tmp_path):
    """VEAS-06 #3: lut_intensity=1.0 emits lut3d=file=...:interp=tetrahedral without split/blend."""
    edl = TimelineEDL(
        task_id="COLOR-TETRA",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(lut_path=Path("grades/film.cube")),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "lut3d=file=grades/film.cube:interp=tetrahedral" in cmd_str
    assert "split[lut_base][lut_src]" not in cmd_str
    assert "blend=all_mode=normal" not in cmd_str


def test_compile_color_grade_lut_intensity_blend(tmp_path):
    """VEAS-06 #4: 0.0 < lut_intensity < 1.0 wraps lut3d with split + blend opacity."""
    edl = TimelineEDL(
        task_id="COLOR-BLEND",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(
            lut_path=Path("grades/film.cube"),
            lut_intensity=0.65,
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert (
        "split[lut_base][lut_src];"
        "[lut_src]lut3d=file=grades/film.cube:interp=tetrahedral[lut_graded];"
        "[lut_base][lut_graded]blend=all_mode=normal:all_opacity=0.65[vcolor]"
    ) in cmd_str


def test_compile_color_grade_lut_zero_and_haldclut_png(tmp_path):
    """VEAS-06 #5: lut_intensity=0.0 skips LUT while keeping eq; .png emits haldclut."""
    edl_zero = TimelineEDL(
        task_id="COLOR-ZERO",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(
            lut_path=Path("grades/film.cube"),
            lut_intensity=0.0,
            contrast=1.1,
        ),
    )
    cmd_zero, _ = compile_timeline_filtergraph(edl_zero, tmp_path)
    zero_str = " ".join(cmd_zero)
    assert "eq=contrast=1.10" in zero_str
    assert "lut3d=" not in zero_str
    assert "haldclut=" not in zero_str

    edl_png = TimelineEDL(
        task_id="COLOR-HALD",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(
            lut_path=Path("grades/kodak_hald.png"),
            lut_intensity=1.0,
        ),
    )
    cmd_png, _ = compile_timeline_filtergraph(edl_png, tmp_path)
    png_str = " ".join(cmd_png)
    assert str(Path("grades/kodak_hald.png")) in png_str
    assert "[1:v]haldclut=interp=tetrahedral[vcolor]" in png_str


def test_compile_color_grade_lut_blend_with_eq_and_effects(tmp_path):
    """VEAS-06 #6: Combined eq + lut3d (lut_intensity=0.65) + EffectsEngine has no pad collisions."""
    from veas.models.creative import EffectDirective, EffectsPlan

    edl = TimelineEDL(
        task_id="COLOR-FX-COMBO",
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("clip.mp4"),
                in_point_sec=0.0,
                out_point_sec=5.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
        color_grade=ColorGradeSpec(
            lut_path=Path("grades/film.cube"),
            lut_intensity=0.65,
            contrast=1.15,
        ),
        effects_plan=EffectsPlan(
            enabled=True,
            directives=[
                EffectDirective(preset="halation_glow", scope="global", intensity=0.5),
                EffectDirective(preset="film_grain", scope="global", intensity=0.3),
            ],
        ),
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "eq=contrast=1.15" in cmd_str
    assert "[vcolor_pre]split[lut_base][lut_src]" in cmd_str
    assert "blend=all_mode=normal:all_opacity=0.65[vcolor]" in cmd_str
    assert "[vcolor]" in cmd_str
    assert "[vfx]" in cmd_str
    assert "-map [vfx]" in cmd_str


def test_veas06_look01_rgb48le_filtergraph_and_windows_path(tmp_path) -> None:
    """VEAS-06 #3 & #4: Look 01 16-bit tetrahedral LUT chain, Windows escaping, and double-effect guard."""
    from pathlib import Path

    from veas.engine.filtergraph import build_look01_color_grade_spec, compile_timeline_filtergraph
    from veas.models.creative import EffectDirective, EffectsPlan
    from veas.models.edl import ExecutionMode, TimelineEDL, VideoSegment

    win_lut = Path(r"C:\Users\Test User\Look 01.cube")
    cg = build_look01_color_grade_spec(lut_path=win_lut)
    seg = VideoSegment(
        segment_id="s1",
        source_path=Path("clip.mp4"),
        in_point_sec=0.0,
        out_point_sec=4.0,
        execution_mode=ExecutionMode.FRAME_ACCURATE,
    )
    effects = EffectsPlan(
        enabled=True,
        directives=[
            EffectDirective(preset="vignette", scope="global", intensity=0.5),
            EffectDirective(preset="film_grain", scope="global", intensity=0.5),
            EffectDirective(preset="halation_glow", scope="global", intensity=0.4),
        ],
    )
    edl = TimelineEDL(
        task_id="LOOK01-FG",
        segments=[seg],
        color_grade=cg,
        effects_plan=effects,
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path / "scratch")
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "scale=in_range=tv:in_color_matrix=bt709:flags=lanczos" in fc
    assert "format=rgb48le" in fc
    assert "lut3d=file=" in fc
    assert ":interp=tetrahedral" in fc
    assert "vignette=PI/8" in fc
    assert "noise=c0s=4:c0f=t" in fc
    # Double vignette/grain skipped; halation_glow still emitted
    assert fc.count("vignette=") == 1
    assert "gblur=" in fc


def test_veas06_slog3_warning_and_contact_sheet_commands(caplog) -> None:
    """VEAS-06 #5 & #6: Non-S-Log3 warning and contact-sheet / comparison-still commands."""
    from pathlib import Path

    from veas.engine.filtergraph import (
        build_comparison_still_command,
        build_contact_sheet_command,
        check_slog3_profile,
    )

    with caplog.at_level("WARNING"):
        warn = check_slog3_profile(color_transfer="bt709")
        assert warn is not None and "S-Log3" in warn
    assert check_slog3_profile(source_log_profile="slog3") is None

    cs_cmd = build_contact_sheet_command(Path("clip.mp4"), Path("sheet.png"), fps=4.0)
    assert "fps=4" in " ".join(cs_cmd)
    assert "drawtext=" in " ".join(cs_cmd)

    cmp_cmd = build_comparison_still_command(
        Path("raw.mp4"), Path("graded.mp4"), Path("cmp.png"), timestamp_sec=2.5
    )
    assert "hstack=inputs=2" in " ".join(cmp_cmd)


def test_build_segment_render_command_and_cubic_kinetic_zoom(tmp_path) -> None:
    """VEAS-01 #5B: Standalone segment command handles autorotate, transpose, HDR fallback, cubic zoom, CFR."""
    from veas.engine.filtergraph import (
        build_cubic_kinetic_zoom_filter,
        build_segment_render_command,
    )

    z_open = build_cubic_kinetic_zoom_filter(1080, 1920, 191, "opener_pull_out")
    assert "1.14-0.12*(1-pow(1-n/191,3))" in z_open
    assert ":eval=frame,crop=1080:1920" in z_open

    z_in = build_cubic_kinetic_zoom_filter(1080, 1920, 30, "ease_out_in")
    assert "1.00+0.12*(1-pow(1-n/30,3))" in z_in

    z_out = build_cubic_kinetic_zoom_filter(1080, 1920, 30, "ease_out_out")
    assert "1.12-0.10*(1-pow(1-n/30,3))" in z_out

    seg = VideoSegment(
        segment_id="shot_000",
        source_path=Path("raw.mov"),
        in_point_sec=1.5,
        out_point_sec=5.32,
        is_hdr=True,
        disable_autorotate=True,
        transpose=1,
        color_filter="eq=contrast=0.92:saturation=0.80:brightness=-0.05",
        kinetic_zoom="opener_pull_out",
        target_frames=191,
    )
    cmd = build_segment_render_command(
        seg, tmp_path / "seg_000.mp4", width=1080, height=1920, fps=50.0, has_zscale=False
    )
    cmd_str = " ".join(cmd)
    assert cmd.index("-display_rotation:v:0") < cmd.index("-i")
    assert "transpose=1,colorspace=all=bt709:iall=bt2020:fast=0,fps=50" in cmd_str
    assert "1.14-0.12*(1-pow(1-n/191,3))" in cmd_str
    assert "eq=contrast=0.92:saturation=0.80:brightness=-0.05" in cmd_str
    assert "-fps_mode cfr -frames:v 191" in cmd_str


def test_edl_stream_copy_guards_for_new_segment_fields_and_premixed_audio(tmp_path) -> None:
    """VEAS-01 #2/#3/#5: New segment fields reject STREAM_COPY; premixed_audio_path bypasses amix/loudnorm."""
    import pytest

    from veas.creative.overlay_engine import OverlayEngine
    from veas.models.creative import OverlayDirective

    for extra_kw in (
        {"is_hdr": True},
        {"color_filter": "eq=contrast=0.95"},
        {"transpose": 1},
        {"kinetic_zoom": "ease_out_in"},
    ):
        with pytest.raises(ValueError, match="STREAM_COPY"):
            TimelineEDL(
                task_id="SC-ERR",
                segments=[
                    VideoSegment(
                        segment_id="s1",
                        source_path=Path("a.mp4"),
                        in_point_sec=0.0,
                        out_point_sec=2.0,
                        execution_mode=ExecutionMode.STREAM_COPY,
                        **extra_kw,
                    )
                ],
            )

    premixed_edl = TimelineEDL(
        task_id="PREMIX-01",
        target_width=1080,
        target_height=1920,
        target_fps=50.0,
        segments=[
            VideoSegment(
                segment_id="s1",
                source_path=Path("clip.mov"),
                in_point_sec=0.0,
                out_point_sec=2.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
                disable_autorotate=True,
                kinetic_zoom="opener_pull_out",
                color_filter="eq=contrast=0.94",
            )
        ],
        audio_bed=AudioBed(source_path=Path("ignored_bed.m4a"), ducking_enabled=True),
        premixed_audio_path=tmp_path / "v5_mixed_audio.wav",
        overlay_plan=OverlayEngine(has_drawtext=False).plan_overlays(
            [
                OverlayDirective(
                    overlay_id="title",
                    overlay_type="lower_third",
                    text="Test",
                    start_sec=0.2,
                    end_sec=1.5,
                )
            ],
            enabled=True,
        ),
    )
    cmd, _ = compile_timeline_filtergraph(premixed_edl, tmp_path)
    cmd_str = " ".join(cmd)
    assert "-display_rotation:v:0 0 -i clip.mov" in cmd_str
    assert "amix=" not in cmd_str
    assert "loudnorm=" not in cmd_str
    assert "-map 1:a:0" in cmd_str
    assert "-c:a aac -b:a 192k -ar 48000" in cmd_str

    # Verify auto_fallback_missing_filters=True triggers Pillow fallback when drawtext is absent
    from unittest.mock import patch

    edl_auto_fb = premixed_edl.model_copy(
        update={
            "overlay_plan": OverlayEngine().plan_overlays(
                [
                    OverlayDirective(
                        overlay_id="title_ascii",
                        overlay_type="lower_third",
                        text="Auto Fallback Title",
                        start_sec=0.2,
                        end_sec=1.5,
                    )
                ],
                enabled=True,
            )
        }
    )
    with patch("veas.creative.overlay_engine.ffmpeg_has_filter", return_value=False):
        cmd_fb, _ = compile_timeline_filtergraph(
            edl_auto_fb, tmp_path, auto_fallback_missing_filters=True
        )
    fb_str = " ".join(cmd_fb)
    assert "drawtext=" not in fb_str
    assert "overlay=" in fb_str
