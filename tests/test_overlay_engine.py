"""Unit tests for OverlayEngine: opt-in gate, PiP, watermark, lower-third, blend_fx, and z-ordering."""

import pytest
from pydantic import ValidationError

from veas.creative.overlay_engine import OverlayEngine
from veas.models.creative import OverlayDirective, OverlayPlan


def test_overlay_engine_opt_in_disabled():
    """Disabled or empty OverlayPlan returns no-op chains and preserves base label."""
    engine = OverlayEngine()
    plan_disabled = engine.plan_overlays(
        [OverlayDirective(overlay_id="wm", overlay_type="watermark", source_path="logo.png")],
        enabled=False,
    )
    assert plan_disabled.enabled is False
    assert plan_disabled.directives == []

    chains, inputs, out_label = engine.compile_overlay_plan(
        plan_disabled, base_label="[vcolor]", start_input_idx=1
    )
    assert chains == []
    assert inputs == []
    assert out_label == "[vcolor]"

    with pytest.raises(ValidationError):
        OverlayPlan(
            enabled=False,
            directives=[
                OverlayDirective(overlay_id="wm", overlay_type="watermark", source_path="logo.png")
            ],
        )


@pytest.mark.parametrize(
    ("position", "expected_xy"),
    [
        ("top_left", "x=20:y=20"),
        ("top_right", "x=W-w-20:y=20"),
        ("bottom_left", "x=20:y=H-h-20"),
        ("bottom_right", "x=W-w-20:y=H-h-20"),
        ("center", "x=(W-w)/2:y=(H-h)/2"),
    ],
)
def test_pip_all_anchor_positions(position, expected_xy):
    """PiP overlay scales to ratio and resolves all anchor coordinates."""
    engine = OverlayEngine()
    d = OverlayDirective(
        overlay_id="pip_1",
        overlay_type="pip",
        source_path="cam.mp4",
        position=position,
        margin_px=20,
        scale_width_ratio=0.25,
        start_sec=2.0,
        end_sec=8.0,
    )
    filt = engine.build_overlay_filter(d, base_label="v0", overlay_input_idx=1, out_label="v1")
    assert "scale=480:-2" in filt
    assert "setpts=PTS-STARTPTS+2.000/TB" in filt
    assert expected_xy in filt
    assert "enable='between(t,2.000,8.000)'" in filt
    assert "eof_action=pass" in filt


def test_watermark_alpha_colorchannelmixer():
    """Watermark applies rgba + colorchannelmixer alpha and eof_action=repeat."""
    engine = OverlayEngine()
    d = OverlayDirective(
        overlay_id="wm_1",
        overlay_type="watermark",
        source_path="brand.png",
        opacity=0.35,
        position="bottom_right",
    )
    filt = engine.build_overlay_filter(d, base_label="v0", overlay_input_idx=1, out_label="v1")
    assert "format=rgba,colorchannelmixer=aa=0.35" in filt
    assert "eof_action=repeat" in filt


def test_lower_third_graphic_and_drawtext_modes():
    """Lower-third supports both graphic PNG overlay and Windows-safe drawtext mode."""
    engine = OverlayEngine()
    d_text = OverlayDirective(
        overlay_id="l3_txt",
        overlay_type="lower_third",
        text="Jane Doe",
        subtitle_text="Director",
        font_path=r"C:\Windows\Fonts\arial.ttf",
        start_sec=3.0,
        end_sec=7.5,
    )
    f_text = engine.build_overlay_filter(d_text, base_label="v0", overlay_input_idx=None, out_label="v1")
    assert "drawtext=text='Jane Doe'" in f_text
    assert r"fontfile=C\:/Windows/Fonts/arial.ttf" in f_text
    assert "box=1" in f_text
    assert "enable='between(t,3.000,7.500)'" in f_text

    d_png = OverlayDirective(
        overlay_id="l3_png",
        overlay_type="lower_third",
        source_path="lower.png",
        start_sec=1.0,
        end_sec=4.0,
    )
    f_png = engine.build_overlay_filter(d_png, base_label="v0", overlay_input_idx=2, out_label="v2")
    assert "overlay=" in f_png
    assert "enable='between(t,1.000,4.000)'" in f_png


def test_blend_fx_screen_and_overlay():
    """blend_fx emits blend=all_mode=...:all_opacity=... with tpad protection."""
    engine = OverlayEngine()
    for mode in ("screen", "overlay"):
        d = OverlayDirective(
            overlay_id=f"fx_{mode}",
            overlay_type="blend_fx",
            source_path="leak.mp4",
            blend_mode=mode,
            opacity=0.6,
            start_sec=1.0,
            end_sec=4.0,
        )
        filt = engine.build_overlay_filter(d, base_label="v0", overlay_input_idx=1, out_label="v1")
        assert f"blend=all_mode={mode}:all_opacity=0.60" in filt
        assert "tpad=stop_mode=clone" in filt
        assert "enable='between(t,1.000,4.000)'" in filt


def test_overlay_deterministic_z_order_and_validation():
    """Mixed overlays sort deterministically by (z_index, default_type_order)."""
    engine = OverlayEngine()
    wm = OverlayDirective(overlay_id="wm", overlay_type="watermark", source_path="w.png")
    pip = OverlayDirective(overlay_id="pip", overlay_type="pip", source_path="p.mp4")
    l3 = OverlayDirective(overlay_id="l3", overlay_type="lower_third", text="Host")
    fx = OverlayDirective(overlay_id="fx", overlay_type="blend_fx", source_path="f.mp4")

    plan = engine.plan_overlays([wm, pip, l3, fx], enabled=True)
    assert [d.overlay_id for d in plan.directives] == ["fx", "pip", "l3", "wm"]

    with pytest.raises(ValidationError):
        OverlayDirective(overlay_id="bad_op", overlay_type="watermark", source_path="w.png", opacity=1.5)
    with pytest.raises(ValidationError):
        OverlayDirective(
            overlay_id="bad_time",
            overlay_type="pip",
            source_path="p.mp4",
            start_sec=5.0,
            end_sec=2.0,
        )
    with pytest.raises(ValidationError):
        OverlayDirective(overlay_id="bad_src", overlay_type="pip")
