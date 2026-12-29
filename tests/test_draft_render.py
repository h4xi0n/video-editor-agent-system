"""Tests for Proxy / Draft render mode in TimelineEDL and filtergraph."""

from pathlib import Path

from veas.engine.filtergraph import compile_timeline_filtergraph
from veas.models.edl import DraftProfile, ExecutionMode, TimelineEDL, VideoSegment


def test_draft_profile_caps_resolution_fps_and_preset(tmp_path: Path) -> None:
    edl = TimelineEDL(
        task_id="draft_test",
        target_width=3840,
        target_height=2160,
        target_fps=60.0,
        draft_profile=DraftProfile(
            enabled=True,
            max_height=720,
            preset="ultrafast",
            crf=28,
            max_fps=30.0,
        ),
        segments=[
            VideoSegment(
                segment_id="seg_1",
                source_path=tmp_path / "in.mp4",
                in_point_sec=0.0,
                out_point_sec=2.0,
                speed_factor=1.5,
                kinetic_zoom="opener_pull_out",
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path / "scratch")
    joined = " ".join(cmd)
    assert "1280:720" in joined
    assert "-preset ultrafast" in joined
    assert "-crf 28" in joined


def test_draft_flag_without_profile_uses_defaults(tmp_path: Path) -> None:
    edl = TimelineEDL(
        task_id="draft_flag_test",
        target_width=1920,
        target_height=1080,
        target_fps=60.0,
        segments=[
            VideoSegment(
                segment_id="seg_1",
                source_path=tmp_path / "in.mp4",
                in_point_sec=0.0,
                out_point_sec=2.0,
                speed_factor=1.5,
                kinetic_zoom="opener_pull_out",
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            )
        ],
    )
    cmd, _ = compile_timeline_filtergraph(edl, tmp_path / "scratch", draft=True)
    joined = " ".join(cmd)
    assert "1280:720" in joined
    assert "-preset ultrafast" in joined
