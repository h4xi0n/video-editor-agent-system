"""Unit tests for opt-in beat-aware TransitionsEngine (VEAS-03)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from veas.creative.transitions_engine import TRANSITION_PRESETS, TransitionsEngine
from veas.models.creative import TransitionDirective, TransitionPlan
from veas.models.edl import VideoSegment


def _make_segments(durations: list[float]) -> list[VideoSegment]:
    return [
        VideoSegment(
            segment_id=f"seg_{i:02d}",
            source_path=Path(f"clip_{i}.mp4"),
            in_point_sec=0.0,
            out_point_sec=d,
        )
        for i, d in enumerate(durations)
    ]


def test_transitions_disabled_returns_empty_plan():
    """Opt-in gate: enabled=False returns empty directives and zero overlap."""
    engine = TransitionsEngine()
    segs = _make_segments([4.0, 5.0, 3.0])
    plan = engine.plan_transitions(segs, enabled=False, beat_times=[1.0, 3.5, 8.0])
    assert plan.enabled is False
    assert plan.directives == []
    assert plan.total_overlap_sec == 0.0
    assert plan.effective_duration_sec == 12.0


def test_transitions_single_clip_no_transitions():
    """Single segment cannot have transitions even when enabled=True."""
    engine = TransitionsEngine()
    segs = _make_segments([5.0])
    plan = engine.plan_transitions(segs, enabled=True)
    assert plan.enabled is False
    assert plan.directives == []
    assert plan.effective_duration_sec == 5.0


def test_transitions_exact_xfade_offsets_and_acrossfade():
    """Recursive xfade offsets and acrossfade filters match exact overlap math."""
    engine = TransitionsEngine()
    segs = _make_segments([4.0, 5.0, 3.0])
    plan = engine.plan_transitions(segs, enabled=True, preset="dissolve", duration_sec=0.5)

    assert plan.enabled is True
    assert len(plan.directives) == 2
    assert plan.directives[0].offset_sec == 3.5
    assert plan.directives[1].offset_sec == 8.0
    assert plan.total_overlap_sec == 1.0
    assert plan.effective_duration_sec == 11.0

    xf = engine.build_xfade_filter(plan.directives[0], "v0", "v1", "vx1")
    af = engine.build_acrossfade_filter(plan.directives[0], "a0", "a1", "ax1")
    assert xf == "[v0][v1]xfade=transition=dissolve:duration=0.500:offset=3.500[vx1]"
    assert af == "[a0][a1]acrossfade=d=0.500:c1=tri:c2=tri[ax1]"


def test_transitions_beat_alignment_snaps_offset():
    """Beat-snapping aligns cut offset to nearest beat within tolerance."""
    engine = TransitionsEngine()
    segs = _make_segments([4.0, 4.0])
    plan = engine.plan_transitions(
        segs,
        enabled=True,
        preset="dissolve",
        duration_sec=0.5,
        beat_times=[1.0, 2.0, 3.6, 5.0],
        snap_tolerance_sec=0.25,
    )
    assert len(plan.directives) == 1
    d = plan.directives[0]
    assert d.beat_snapped is True
    assert d.offset_sec == 3.6
    assert 0.05 <= d.duration_sec <= 0.45 * 4.0


def test_transitions_duration_clamped_on_short_clips():
    """Short clips clamp transition duration <= 0.45 * min(D_i, D_{i+1})."""
    engine = TransitionsEngine()
    segs = _make_segments([0.6, 0.6])
    plan = engine.plan_transitions(segs, enabled=True, duration_sec=1.0)
    assert len(plan.directives) == 1
    d = plan.directives[0]
    assert d.duration_sec <= 0.45 * 0.6 + 1e-6
    assert d.offset_sec >= 0.0


def test_transitions_preset_registry_valid_ffmpeg_names():
    """Every curated preset maps to valid xfade and acrossfade filters."""
    engine = TransitionsEngine()
    for name, preset_obj in TRANSITION_PRESETS.items():
        d = TransitionDirective(
            from_segment_id="seg_00",
            to_segment_id="seg_01",
            preset=name,
            duration_sec=preset_obj.default_duration_sec,
            offset_sec=2.0,
            audio_curve=preset_obj.audio_curve,
        )
        xf = engine.build_xfade_filter(d, "v0", "v1", "vx1")
        af = engine.build_acrossfade_filter(d, "a0", "a1", "ax1")
        assert f"xfade=transition={preset_obj.xfade_name}" in xf
        assert f"c1={preset_obj.audio_curve}:c2={preset_obj.audio_curve}" in af


def test_transition_plan_model_frozen_and_opt_in_validator():
    """TransitionPlan enforces frozen=True, extra='forbid', and enabled=False gate."""
    with pytest.raises(ValidationError):
        TransitionPlan(
            enabled=False,
            directives=[
                TransitionDirective(
                    from_segment_id="seg_00",
                    to_segment_id="seg_01",
                    duration_sec=0.5,
                    offset_sec=1.0,
                )
            ],
            effective_duration_sec=5.0,
        )

    plan = TransitionPlan(enabled=False, effective_duration_sec=5.0)
    with pytest.raises(ValidationError):
        plan.enabled = True  # type: ignore[misc]


def test_transitions_flare_leak_and_opt_in_sfx():
    """VEAS-03 #2 & Edge #1: Opt-in SFX/flare gating, flare_leak FlareSpec, and empty/single-clip edge."""
    engine = TransitionsEngine()
    segs = _make_segments([3.0, 3.0, 3.0])

    # Disabled gate ignores sfx_enabled
    off_plan = engine.plan_transitions(segs, enabled=False, sfx_enabled=True, preset="flare_leak")
    assert off_plan.enabled is False
    assert off_plan.directives == []

    # Single-clip gate with sfx_enabled=True
    single_plan = engine.plan_transitions(_make_segments([3.0]), enabled=True, sfx_enabled=True)
    assert single_plan.enabled is False
    assert single_plan.directives == []

    # Enabled without sfx_enabled keeps sfx=None
    plain_plan = engine.plan_transitions(segs, enabled=True, preset="dissolve")
    assert all(d.sfx is None and d.flare is None for d in plain_plan.directives)

    # flare_leak + sfx_enabled=True attaches FlareSpec and flare_shimmer TransitionSfxSpec
    flare_plan = engine.plan_transitions(
        segs,
        enabled=True,
        preset="flare_leak",
        sfx_enabled=True,
        sfx_gain_db=-4.0,
    )
    assert len(flare_plan.directives) == 2
    for d in flare_plan.directives:
        assert d.flare is not None
        assert d.flare.mode == "procedural"
        assert d.sfx is not None
        assert d.sfx.preset == "flare_shimmer"
        assert d.sfx.gain_db == -4.0

    # Short clips clamp duration and sfx duration
    short_plan = engine.plan_transitions(
        _make_segments([0.6, 0.6]), enabled=True, sfx_enabled=True, sfx_preset="whoosh_whip"
    )
    assert short_plan.directives[0].duration_sec <= 0.45 * 0.6 + 1e-6
    assert short_plan.directives[0].sfx is not None
    assert short_plan.directives[0].sfx.preset == "whoosh_whip"


def test_transitions_expanded_presets_and_tier_a_custom_expr():
    """VEAS-04 #6: Expanded preset registry and Tier A xfade=transition=custom expressions."""
    from veas.creative.transitions_engine import TRANSITION_PRESETS
    from veas.models.creative import TransitionDirective

    for name in (
        "cross_zoom",
        "directional_warp",
        "glitch_displace",
        "linear_blur",
        "hblur",
        "pixelize",
        "diag_wipe",
    ):
        assert name in TRANSITION_PRESETS

    engine = TransitionsEngine()
    luma_dir = TransitionDirective(
        from_segment_id="s0",
        to_segment_id="s1",
        edit_type="transition",
        backend="ffmpeg_custom",
        preset="luma_fade",
        duration_sec=0.5,
        offset_sec=2.5,
    )
    luma_filter = engine.build_xfade_filter(luma_dir, "v0", "v1", "vconcat")
    assert "xfade=transition=custom:" in luma_filter
    assert "expr='" in luma_filter
    assert "lerp(A,B" in luma_filter

    whip_dir = TransitionDirective(
        from_segment_id="s0",
        to_segment_id="s1",
        edit_type="transition",
        backend="ffmpeg_custom",
        preset="whip_pan",
        duration_sec=0.18,
        offset_sec=2.82,
    )
    whip_filter = engine.build_xfade_filter(whip_dir, "v0", "v1", "vconcat")
    assert "xfade=transition=custom:" in whip_filter
    assert "expr='" in whip_filter


def test_veas06_strip_transition_and_wheel_portal_filters() -> None:
    """VEAS-06 #9: strip_transition and wheel_portal filter builders."""
    from veas.creative.transitions_engine import TransitionsEngine

    strip_f = TransitionsEngine.build_strip_transition_filter(
        "v0", "v1", "vx1", duration_sec=0.65, offset_sec=8.5
    )
    assert "xfade=transition=custom" in strip_f
    assert "0.17+0.33" in strip_f

    portal_f = TransitionsEngine.build_wheel_portal_filter(
        "v1", "v2", "vx2", center_x=0.45, center_y=0.60, duration_sec=0.70, offset_sec=13.3
    )
    assert "xfade=transition=custom" in portal_f
    assert "W*0.450" in portal_f
    assert "H*0.600" in portal_f


def test_zoomin_settb_safeguard_and_pair_filter() -> None:
    """VEAS-01 #1C: zoomin/cross_zoom emit settb=1/1000 while dissolve preserves legacy output."""
    engine = TransitionsEngine()
    d_zoom = TransitionDirective(
        from_segment_id="s0",
        to_segment_id="s1",
        edit_type="transition",
        backend="ffmpeg_xfade",
        preset="cross_zoom",
        duration_sec=0.40,
        offset_sec=3.60,
    )
    zoom_f = engine.build_xfade_filter(d_zoom, "v0", "v1", "vx1")
    assert "[v0]settb=1/1000[v0_tb];" in zoom_f
    assert "[v1]settb=1/1000[v1_tb];" in zoom_f
    assert "[v0_tb][v1_tb]xfade=transition=zoomin:duration=0.400:offset=3.600[vx1]" in zoom_f

    d_dissolve = d_zoom.model_copy(update={"preset": "dissolve"})
    assert (
        engine.build_xfade_filter(d_dissolve, "v0", "v1", "vx1")
        == "[v0][v1]xfade=transition=dissolve:duration=0.400:offset=3.600[vx1]"
    )

    pair_f = TransitionsEngine.build_xfade_pair_filter(
        "0:v", "1:v", "v", transition="zoomin", duration_sec=0.20, offset_sec=1.80
    )
    assert (
        pair_f
        == "[0:v]settb=1/1000,setpts=PTS-STARTPTS[v0];"
        "[1:v]settb=1/1000,setpts=PTS-STARTPTS[v1];"
        "[v0][v1]xfade=transition=zoomin:duration=0.200:offset=1.800[v]"
    )
