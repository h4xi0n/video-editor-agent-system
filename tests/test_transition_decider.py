"""Unit tests for TransitionDecider editorial cut-boundary classifier (VEAS-04)."""

from pathlib import Path
from typing import List

import pytest

from veas.creative.transition_decider import TransitionDecider
from veas.models.creative import (
    BoundarySignals,
    MusicStructure,
    MusicZone,
    StoryBeat,
    StorylinePlan,
)
from veas.models.edl import VideoSegment


def _make_segments(durations: List[float]) -> List[VideoSegment]:
    return [
        VideoSegment(
            segment_id=f"seg_{i:02d}",
            source_path=Path(f"clip_{i}.mp4"),
            in_point_sec=0.0,
            out_point_sec=d,
        )
        for i, d in enumerate(durations)
    ]


def test_transition_decider_disabled_and_single_clip() -> None:
    decider = TransitionDecider()
    segs = _make_segments([4.0, 4.0, 4.0])

    off_plan = decider.decide_transitions(segs, enabled=False)
    assert off_plan.enabled is False
    assert off_plan.directives == []
    assert off_plan.total_overlap_sec == 0.0
    assert off_plan.effective_duration_sec == pytest.approx(12.0)

    single_plan = decider.decide_transitions(_make_segments([5.0]), enabled=True)
    assert single_plan.enabled is False
    assert single_plan.directives == []
    assert single_plan.total_overlap_sec == 0.0


def test_transition_decider_uniform_mode() -> None:
    decider = TransitionDecider()
    segs = _make_segments([4.0, 4.0, 4.0])

    plan = decider.decide_transitions(
        segs,
        enabled=True,
        editorial_mode="uniform",
        preset="dissolve",
    )
    assert plan.enabled is True
    assert plan.editorial_mode == "uniform"
    assert plan.transition_count == 2
    assert plan.hard_cut_count == 0
    assert plan.split_edit_count == 0
    assert all(d.edit_type == "transition" and d.preset == "dissolve" for d in plan.directives)


def test_transition_decider_macro_split_edit_hard_cut_and_clamp() -> None:
    decider = TransitionDecider()
    # 5 segments -> 4 boundaries:
    # b0: act boundary -> transition (fadeblack)
    # b1: high scene_delta -> transition (luma_fade)
    # b2: incoming speech -> j_cut (audio_lead_sec in 0.5-1.5s)
    # b3: intra-act silence -> hard_cut
    segs = _make_segments([4.0, 4.0, 4.0, 4.0, 4.0])
    story = StorylinePlan(
        task_id="T-DEC",
        music=MusicStructure(
            source_path="music.mp3",
            bpm=120.0,
            duration_sec=20.0,
            beat_times=[4.0, 8.0, 12.0, 16.0],
            zones=[
                MusicZone(
                    start_sec=0.0,
                    end_sec=20.0,
                    zone_type="drop",
                    mean_energy=0.6,
                    peak_energy=0.8,
                )
            ],
            drop_timestamp_sec=8.0,
        ),
        beats=[
            StoryBeat(
                act="hook",
                source_path="clip_0.mp4",
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=0.0,
                timeline_end_sec=4.0,
                narrative_role="hook",
            ),
            StoryBeat(
                act="setup",
                source_path="clip_1.mp4",
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=4.0,
                timeline_end_sec=8.0,
                narrative_role="setup",
            ),
            StoryBeat(
                act="setup",
                source_path="clip_2.mp4",
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=8.0,
                timeline_end_sec=12.0,
                narrative_role="setup",
            ),
            StoryBeat(
                act="setup",
                source_path="clip_3.mp4",
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=12.0,
                timeline_end_sec=16.0,
                narrative_role="setup",
            ),
            StoryBeat(
                act="setup",
                source_path="clip_4.mp4",
                in_sec=0.0,
                out_sec=4.0,
                timeline_start_sec=16.0,
                timeline_end_sec=20.0,
                narrative_role="setup",
            ),
        ],
        total_duration_sec=20.0,
    )

    plan = decider.decide_transitions(
        segs,
        enabled=True,
        editorial_mode="auto",
        storyline_plan=story,
        scene_deltas=[0.20, 0.72, 0.15, 0.10],
        speech_intervals=[(12.1, 13.5)],  # right_leading_speech at b2 (cut_time=12.0)
    )
    assert plan.enabled is True
    assert plan.editorial_mode == "auto"
    assert len(plan.directives) == 4
    assert plan.directives[0].edit_type == "transition"
    assert plan.directives[1].edit_type == "transition"
    assert plan.directives[1].preset == "luma_fade"
    assert plan.directives[1].backend == "ffmpeg_custom"
    assert plan.directives[2].edit_type == "j_cut"
    assert 0.5 <= plan.directives[2].audio_lead_sec <= 1.5
    assert plan.directives[3].edit_type == "hard_cut"
    assert plan.directives[3].duration_sec == 0.0
    assert plan.transition_count == 2
    assert plan.split_edit_count == 1
    assert plan.hard_cut_count == 1

    # Beat drop triggers transition and trailing speech triggers l_cut
    beat_plan = decider.decide_transitions(
        _make_segments([4.0, 4.0, 4.0]),
        enabled=True,
        editorial_mode="auto",
        beat_times=[4.0],
        beat_energies=[0.90],
        speech_intervals=[(7.6, 8.0)],  # left_trailing_speech at b1 (cut_time=8.0)
    )
    assert beat_plan.directives[0].edit_type == "transition"
    assert beat_plan.directives[1].edit_type == "l_cut"
    assert 0.5 <= beat_plan.directives[1].audio_linger_sec <= 1.5

    # Micro-cut (< 1.2s) and clamped overlap (< 0.10s) force hard_cut
    micro_plan = decider.decide_transitions(
        _make_segments([0.9, 4.0]),
        enabled=True,
        editorial_mode="auto",
        boundary_signals=[BoundarySignals(act_boundary=True, scene_delta=0.9)],
    )
    assert micro_plan.directives[0].edit_type == "hard_cut"
    assert micro_plan.directives[0].duration_sec == 0.0


def test_transition_decider_missing_signals_and_deterministic() -> None:
    decider = TransitionDecider()
    segs = _make_segments([3.5, 4.0, 3.0])

    plan_a = decider.decide_transitions(
        segs,
        enabled=True,
        editorial_mode="auto",
        storyline_plan=None,
        scene_deltas=None,
        speech_intervals=None,
        beat_times=None,
    )
    plan_b = decider.decide_transitions(
        segs,
        enabled=True,
        editorial_mode="auto",
        storyline_plan=None,
        scene_deltas=None,
        speech_intervals=None,
        beat_times=None,
    )
    assert plan_a == plan_b
    assert plan_a.hard_cut_count == 2
    assert plan_a.total_overlap_sec == 0.0
    assert plan_a.effective_duration_sec == pytest.approx(10.5)


def test_veas06_beat_sync_reel_editorial_validation(tmp_path) -> None:
    """VEAS-06 #9: beat_sync_reel forbids whip_pan/flash/mid-reel repeats, allows end ramp & B&W band."""
    from pathlib import Path

    import pytest

    from veas.creative.transition_decider import TransitionDecider
    from veas.models.creative import Look01EditPlan, Look01SegmentSpec
    from veas.models.edl import VideoSegment

    decider = TransitionDecider()
    segs = [
        VideoSegment(
            segment_id="s1", source_path=Path("a.mp4"), in_point_sec=0.0, out_point_sec=3.0
        ),
        VideoSegment(
            segment_id="s2", source_path=Path("b.mp4"), in_point_sec=0.0, out_point_sec=3.0
        ),
    ]
    with pytest.raises(ValueError, match="forbidden"):
        decider.decide_transitions(
            segs,
            enabled=True,
            editorial_mode="uniform",
            editorial_profile="beat_sync_reel",
            preset="whip_pan",
        )

    plan_ok = decider.decide_transitions(
        segs,
        enabled=True,
        editorial_mode="uniform",
        editorial_profile="beat_sync_reel",
        preset="strip_transition",
    )
    assert plan_ok.directives[0].preset == "strip_transition"

    bad_edit = Look01EditPlan(
        segments=[
            Look01SegmentSpec(
                segment_id="1", source_clip="a.mp4", in_point_sec=0.0, out_point_sec=2.0
            ),
            Look01SegmentSpec(
                segment_id="2", source_clip="a.mp4", in_point_sec=2.0, out_point_sec=4.0
            ),
        ]
    )
    assert len(TransitionDecider.validate_look01_edit_plan(bad_edit)) == 1

    good_edit = Look01EditPlan(
        segments=[
            Look01SegmentSpec(
                segment_id="1", source_clip="a.mp4", in_point_sec=0.0, out_point_sec=2.0
            ),
            Look01SegmentSpec(
                segment_id="2",
                source_clip="a.mp4",
                in_point_sec=2.0,
                out_point_sec=3.2,
                is_bw_band=True,
            ),
            Look01SegmentSpec(
                segment_id="3",
                source_clip="a.mp4",
                in_point_sec=3.2,
                out_point_sec=5.0,
                is_end_ramp=True,
            ),
        ]
    )
    assert TransitionDecider.validate_look01_edit_plan(good_edit) == []
