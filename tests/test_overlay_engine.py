"""Unit tests for OverlayEngine: opt-in gate, PiP, watermark, lower-third, blend_fx, and z-ordering."""

from pathlib import Path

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
    f_text = engine.build_overlay_filter(
        d_text, base_label="v0", overlay_input_idx=None, out_label="v1"
    )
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
        OverlayDirective(
            overlay_id="bad_op", overlay_type="watermark", source_path="w.png", opacity=1.5
        )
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


@pytest.mark.unit
def test_indic_lower_third_renders_png_and_compiles_overlay(tmp_path: Path) -> None:
    """VEAS-05 #10: Indic lower_third renders PNG via TextRenderer and compiles overlay=."""
    from types import SimpleNamespace

    from veas.models.creative import FontCatalogEntry, FontLicenseTier, TextStyleProfile

    dummy_font = tmp_path / "CustomMalayalam.ttf"
    dummy_font.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)
    dummy_png = tmp_path / "rendered_ml.png"
    dummy_png.write_bytes(b"\x89PNG\r\n\x1a\n")

    fake_fm = SimpleNamespace(
        resolve_font=lambda **kw: (
            FontCatalogEntry(
                family="CustomMalayalam",
                scripts=["ml"],
                license="PERSONAL_USE_ONLY",
                license_tier=FontLicenseTier.PERSONAL_USE_ONLY,
                filename="CustomMalayalam.ttf",
                local_path=dummy_font,
            ),
            "PERSONAL_USE_ONLY font 'CustomMalayalam.ttf' selected",
        )
    )
    fake_tr = SimpleNamespace(render_text_png=lambda *a, **kw: dummy_png)

    engine = OverlayEngine(font_manager=fake_fm, text_renderer=fake_tr)  # type: ignore[arg-type]
    directive = OverlayDirective(
        overlay_id="ml_01",
        overlay_type="lower_third",
        text="മലയാളം",
        style_profile=TextStyleProfile(fill_hex="#FFFFFF"),
        start_sec=1.0,
        end_sec=4.0,
    )
    plan = engine.plan_overlays([directive], enabled=True)
    resolved = plan.directives[0]
    assert resolved.source_path == str(dummy_png)
    assert resolved.render_as_png is True
    assert resolved.script == "ml"
    assert resolved.license_warning is not None
    assert "PERSONAL_USE_ONLY" in resolved.license_warning

    chains, extra_inputs, out_label = engine.compile_overlay_plan(
        plan, base_label="[vbase]", start_input_idx=1
    )
    assert len(extra_inputs) == 1
    assert extra_inputs[0] == (dummy_png, True)
    assert "overlay=" in chains[0]
    assert "drawtext=" not in chains[0]
    assert out_label == "[vov]"


@pytest.mark.unit
def test_ascii_lower_third_preserves_drawtext_path() -> None:
    """VEAS-05 #11: Plain ASCII lower_third without render_as_png/style_profile keeps drawtext."""
    engine = OverlayEngine()
    directive = OverlayDirective(
        overlay_id="ascii_01",
        overlay_type="lower_third",
        text="Hello World",
        start_sec=0.0,
        end_sec=3.0,
    )
    plan = engine.plan_overlays([directive], enabled=True)
    assert plan.directives[0].source_path is None
    chains, extra_inputs, _ = engine.compile_overlay_plan(
        plan, base_label="[vbase]", start_input_idx=1
    )
    assert extra_inputs == []
    assert "drawtext=" in chains[0]
    assert "overlay=" not in chains[0]


def test_veas06_rembg_cutout_and_missing_dependency_fallback(monkeypatch) -> None:
    """VEAS-06 #10: rembg cut-out mask smoothing, ride-in/bw_band filters, and MissingDependencyError."""
    import builtins
    import sys
    from types import ModuleType

    import numpy as np
    import pytest

    from veas.creative.overlay_engine import MissingDependencyError, OverlayEngine

    # 1. Missing rembg -> MissingDependencyError with pip install veas[segmentation] hint
    orig_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "rembg":
            raise ImportError("No module named 'rembg'")
        return orig_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "rembg", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(MissingDependencyError, match=r"veas\[segmentation\]"):
        OverlayEngine.extract_cutout_masks([np.zeros((16, 16, 3), dtype=np.uint8)])

    # 2. Mocked rembg module -> temporal median + feathering
    monkeypatch.setattr(builtins, "__import__", orig_import)
    fake_rembg = ModuleType("rembg")
    fake_rembg.new_session = lambda model_name: f"session:{model_name}"  # type: ignore[attr-defined]

    def fake_remove(frame, session=None):
        out = np.zeros((frame.shape[0], frame.shape[1], 4), dtype=np.uint8)
        out[4:12, 4:12, 3] = 255
        return out

    fake_rembg.remove = fake_remove  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rembg", fake_rembg)

    frames = [np.zeros((16, 16, 3), dtype=np.uint8) for _ in range(4)]
    masks = OverlayEngine.extract_cutout_masks(frames, temporal_window=3, feather_px=2)
    assert len(masks) == 4
    assert masks[0].shape == (16, 16)
    assert 0.0 <= float(masks[0].min()) <= float(masks[0].max()) <= 1.0

    ride_f = OverlayEngine.build_cutout_ride_in_filter(
        base_label="v0", cutout_input_idx=1, out_label="v_cut", start_sec=0.70, end_sec=1.45
    )
    assert "overlay=x=" in ride_f and "pow(1-min(1" in ride_f

    bw_f = OverlayEngine.build_bw_band_filter(
        base_label="v_cut", out_label="v_bw", start_sec=11.25, end_sec=12.45
    )
    assert "hue=s=0" in bw_f and "between(t,11.250,12.450)" in bw_f


def test_bw_mask_assets_filter_and_compile(tmp_path: Path) -> None:
    """VEAS-01 #4C: bw_mask generates translucent mask + soft shadow and compiles maskedmerge."""
    from PIL import Image

    mask_p = tmp_path / "mask.png"
    shad_p = tmp_path / "shadow.png"
    OverlayEngine.generate_frosted_text_mask_assets(
        "2026", mask_p, shad_p, width=320, height=240, font_size=80
    )
    assert mask_p.is_file() and shad_p.is_file()
    with Image.open(mask_p) as m_img:
        assert m_img.mode == "L"
        assert m_img.size == (320, 240)
        assert m_img.getextrema()[1] <= 180
    with Image.open(shad_p) as s_img:
        assert s_img.mode == "RGBA"
        assert s_img.size == (320, 240)

    engine = OverlayEngine()
    d = OverlayDirective(
        overlay_id="year_mask",
        overlay_type="bw_mask",
        source_path=str(mask_p),
        shadow_path=str(shad_p),
        start_sec=0.25,
        end_sec=3.82,
        fade_in_sec=0.35,
        bw_contrast=1.05,
        bw_brightness=0.28,
    )
    plan = engine.plan_overlays([d], enabled=True)
    chains, extra_inputs, out_label = engine.compile_overlay_plan(
        plan, base_label="[v0]", start_input_idx=1
    )
    assert out_label == "[vov]"
    assert extra_inputs == [(mask_p, True), (shad_p, True)]
    assert "format=gbrp" in chains[0]
    assert "eq=contrast=1.05:brightness=0.28" in chains[0]
    assert "overlay=0:0:enable='between(t,0.250,3.820)':format=rgb" in chains[0]
    assert "maskedmerge=enable='between(t,0.250,3.820)'" in chains[0]


def test_pillow_fallback_for_ascii_lower_third_and_subtitle_png(tmp_path: Path) -> None:
    """VEAS-01 #4C: has_drawtext=False / auto_pillow_fallback converts ASCII lower_third to PNG overlay."""
    from PIL import Image

    from veas.creative.text_renderer import TextRenderer

    tr = TextRenderer(cache_dir=tmp_path / "cache")
    engine = OverlayEngine(text_renderer=tr, has_drawtext=False)
    d = OverlayDirective(
        overlay_id="l3_ascii",
        overlay_type="lower_third",
        text="Memories I Didn't Want To End",
        start_sec=0.75,
        end_sec=3.82,
    )
    plan = engine.plan_overlays([d], enabled=True)
    assert plan.directives[0].render_as_png is True
    assert plan.directives[0].source_path is not None
    assert Path(plan.directives[0].source_path).is_file()

    chains, extra_inputs, _ = engine.compile_overlay_plan(
        plan, base_label="[v0]", start_input_idx=1
    )
    assert len(extra_inputs) == 1
    assert "overlay=" in chains[0]
    assert "drawtext=" not in chains[0]

    sub_png = tmp_path / "sub_overlay.png"
    OverlayEngine.render_subtitle_overlay_png(
        "M E M O R I E S", sub_png, width=400, height=300, font_size=24
    )
    assert sub_png.is_file()
    with Image.open(sub_png) as img:
        assert img.mode == "RGBA"
        assert img.size == (400, 300)
