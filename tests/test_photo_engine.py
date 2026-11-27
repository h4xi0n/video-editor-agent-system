"""Unit tests for PhotoToVideoEngine: opt-in gate, Ken Burns zoompan, framing, and beat alignment."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from veas.creative.photo_engine import PHOTO_MOTION_PRESETS, PhotoToVideoEngine
from veas.models.creative import PhotoPlan, PhotoSegmentDirective


def test_photo_engine_opt_in_disabled():
    """Disabled or empty photo requests return zero-directive no-op PhotoPlan."""
    engine = PhotoToVideoEngine()
    disabled = engine.plan_photos(["a.jpg", "b.png"], enabled=False)
    assert disabled.enabled is False
    assert disabled.directives == []
    assert disabled.total_duration_sec == 0.0

    empty = engine.plan_photos([], enabled=True)
    assert empty.enabled is False
    assert empty.directives == []

    with pytest.raises(ValidationError):
        PhotoPlan(
            enabled=False,
            directives=[
                PhotoSegmentDirective(
                    segment_id="p0",
                    source_path="a.jpg",
                    duration_sec=3.0,
                )
            ],
        )


def test_zoompan_presets_and_static_bypass():
    """All 5 motion presets emit deterministic zoompan or static fps bypass."""
    engine = PhotoToVideoEngine()
    assert set(PHOTO_MOTION_PRESETS.keys()) == {
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "static_clean",
    }

    plan_in = engine.plan_photos(
        ["hero.jpg"],
        enabled=True,
        motion_preset="zoom_in",
        default_duration_sec=4.0,
        target_fps=24.0,
    )
    f_in = engine.build_photo_filter(plan_in.directives[0], 0, out_v_label="v0", out_a_label="a0")
    assert "zoompan=z='min(zoom+0.0015,1.15)'" in f_in
    assert "d=96:fps=24.0:s=1920x1080" in f_in
    assert "setsar=1,format=yuv420p,settb=AVTB[v0]" in f_in
    assert "anullsrc=channel_layout=stereo:sample_rate=48000,atrim=duration=4.000" in f_in

    plan_out = engine.plan_photos(["hero.jpg"], enabled=True, motion_preset="zoom_out")
    f_out = engine.build_photo_filter(plan_out.directives[0], 0)
    assert "zoompan=z='if(eq(on,0),1.15,max(1.0,zoom-0.0015))'" in f_out

    plan_left = engine.plan_photos(["hero.jpg"], enabled=True, motion_preset="pan_left")
    f_left = engine.build_photo_filter(plan_left.directives[0], 0)
    assert "x='(iw-iw/zoom)*(1-on/" in f_left

    plan_right = engine.plan_photos(["hero.jpg"], enabled=True, motion_preset="pan_right")
    f_right = engine.build_photo_filter(plan_right.directives[0], 0)
    assert "x='(iw-iw/zoom)*(on/" in f_right

    plan_static = engine.plan_photos(["hero.jpg"], enabled=True, motion_preset="static_clean")
    f_static = engine.build_photo_filter(plan_static.directives[0], 0)
    assert "zoompan=" not in f_static
    assert "fps=30.0,setsar=1,format=yuv420p,settb=AVTB[v0]" in f_static


def test_framing_blur_pillarbox_vs_crop_fill():
    """blur_pillarbox emits split+boxblur+overlay; crop_fill emits scale+crop without boxblur."""
    engine = PhotoToVideoEngine()
    p_blur = engine.plan_photos(["portrait.png"], enabled=True, framing_mode="blur_pillarbox")
    f_blur = engine.build_photo_filter(p_blur.directives[0], 1)
    assert "split=2[bg_1][fg_1]" in f_blur
    assert "boxblur=20:5" in f_blur
    assert "overlay=(W-w)/2:(H-h)/2" in f_blur

    p_crop = engine.plan_photos(["portrait.png"], enabled=True, framing_mode="crop_fill")
    f_crop = engine.build_photo_filter(p_crop.directives[0], 1)
    assert "boxblur" not in f_crop
    assert "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1" in f_crop


def test_beat_aligned_durations_and_fallback():
    """Durations snap to beat_times or bpm and clamp to [min, max]; fallback uses default."""
    engine = PhotoToVideoEngine()
    beats = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 6.0, 8.0, 10.0]
    plan_beats = engine.plan_photos(
        ["a.jpg", "b.webp"],
        enabled=True,
        default_duration_sec=3.2,
        min_duration_sec=1.5,
        max_duration_sec=8.0,
        beat_times=beats,
    )
    assert all(d.beat_snapped for d in plan_beats.directives)
    assert all(1.5 <= d.duration_sec <= 8.0 for d in plan_beats.directives)

    plan_bpm = engine.plan_photos(
        ["a.jpg"],
        enabled=True,
        default_duration_sec=3.2,
        bpm=120.0,
    )
    assert plan_bpm.directives[0].beat_snapped is True
    assert plan_bpm.directives[0].duration_sec == 3.0

    plan_fallback = engine.plan_photos(
        ["a.jpg"],
        enabled=True,
        default_duration_sec=3.5,
    )
    assert plan_fallback.directives[0].beat_snapped is False
    assert plan_fallback.directives[0].duration_sec == 3.5


def test_photo_input_args_and_validation():
    """build_photo_input_args emits -loop 1 -t; invalid extensions and odd dimensions fail."""
    engine = PhotoToVideoEngine()
    plan = engine.plan_photos([Path("shot.tiff")], enabled=True, default_duration_sec=4.5)
    args = engine.build_photo_input_args(plan.directives[0])
    assert args[:4] == ["-loop", "1", "-t", "4.500"]
    assert args[4] == "-i"

    with pytest.raises(ValueError, match="Unsupported photo extension"):
        engine.plan_photos(["notes.txt"], enabled=True)

    with pytest.raises(ValueError, match="even"):
        engine.plan_photos(["a.jpg"], enabled=True, target_width=1921)

    with pytest.raises(ValidationError):
        PhotoSegmentDirective(
            segment_id="bad",
            source_path="bad.mp3",
            duration_sec=3.0,
        )
