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
