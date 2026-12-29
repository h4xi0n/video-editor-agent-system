"""Unit tests for StyleTransfer."""

from pathlib import Path

import numpy as np
import pytest

from veas.creative.style_transfer import StyleTransfer
from veas.models.creative import (
    AudioProfile,
    ColorGradeProfile,
    CreativeTrendProfile,
    DominantPalette,
    StyleFeatureVector,
    SubtitleStyleProfile,
)

pytestmark = pytest.mark.unit


class TestMatchMood:
    @pytest.mark.parametrize(
        "sat,bright,lab,bpm,expected",
        [
            (0.80, 0.60, [[50.0, 10.0, 10.0]], 128.0, "vibrant-pop"),
            (0.65, 0.25, [[20.0, 5.0, -10.0]], 100.0, "neon-noir"),
            (0.15, 0.30, [[30.0, 0.0, 0.0]], 70.0, "desaturated-drama"),
            (0.50, 0.75, [[70.0, 15.0, 20.0]], 90.0, "golden-hour"),
            (0.50, 0.45, [[45.0, 15.0, 20.0]], 90.0, "warm-analog"),
            (0.55, 0.50, [[50.0, -5.0, -20.0]], 110.0, "cool-tech"),
            (0.32, 0.50, [[50.0, -5.0, -20.0]], 90.0, "cool-blue"),
            (0.45, 0.50, [[50.0, 0.0, 0.0]], 100.0, "neutral"),
        ],
    )
    def test_all_8_mood_branches(self, sat, bright, lab, bpm, expected):
        palette = DominantPalette(
            hex_colors=["#808080"],
            lab_centroids=lab,
            saturation_mean=sat,
            brightness_mean=bright,
        )
        audio = AudioProfile(
            bpm=bpm,
            beat_times=[],
            spectral_centroid_mean=2000.0,
            zcr_mean=0.05,
            energy_envelope=[],
            tempo_stability=0.1,
        )
        st = StyleTransfer()
        assert st.match_mood(palette=palette, audio=audio) == expected


class TestSelectSubtitleStyle:
    def test_frantic_motion_gives_kinetic_bounce(self, fixture_motion_frantic):
        st = StyleTransfer()
        style = st.select_subtitle_style(fixture_motion_frantic)
        assert isinstance(style, SubtitleStyleProfile)
        assert style.animation == "kinetic-bounce"

    def test_gentle_motion_gives_fade(self, fixture_motion_gentle):
        st = StyleTransfer()
        style = st.select_subtitle_style(fixture_motion_gentle)
        assert style.animation == "fade"

    def test_dynamic_motion_gives_word_reveal_or_bounce(
        self, fixture_motion_dynamic, fixture_audio_profile_energetic, fixture_audio_profile_slow
    ):
        st = StyleTransfer()
        fast_style = st.select_subtitle_style(
            fixture_motion_dynamic, fixture_audio_profile_energetic
        )
        assert fast_style.animation == "word-reveal"
        slow_style = st.select_subtitle_style(fixture_motion_dynamic, fixture_audio_profile_slow)
        assert slow_style.animation == "kinetic-bounce"

    def test_static_motion_gives_fade(self, fixture_motion_static):
        st = StyleTransfer()
        style = st.select_subtitle_style(fixture_motion_static)
        assert style.animation == "fade"


class TestDeriveStyle:
    def test_full_integration_returns_tuple(self, fixture_reference_analysis):
        st = StyleTransfer()
        color_profile, subtitle_profile = st.derive_style(fixture_reference_analysis)
        assert isinstance(color_profile, ColorGradeProfile)
        assert isinstance(subtitle_profile, SubtitleStyleProfile)

    def test_derived_mood_matches_color_profile(self, fixture_reference_analysis):
        st = StyleTransfer()
        expected_mood = st.match_mood(
            palette=fixture_reference_analysis.palette,
            audio=fixture_reference_analysis.audio,
        )
        color_profile, _ = st.derive_style(fixture_reference_analysis)
        assert color_profile.mood == expected_mood


class TestHistogramMatch:
    def test_apply_histogram_match_lut_preserves_shape_and_dtype(self):
        rng = np.random.default_rng(42)
        ref = rng.integers(0, 256, size=(32, 32, 3), dtype=np.uint8)
        tgt = rng.integers(0, 128, size=(32, 32, 3), dtype=np.uint8)
        matched = StyleTransfer.apply_histogram_match_lut(ref, tgt)
        assert matched.shape == tgt.shape
        assert matched.dtype == np.uint8


def _make_trend_profile() -> CreativeTrendProfile:
    from datetime import datetime, timezone

    from veas.models.creative import StyleArchetype

    fv = StyleFeatureVector(
        avg_shot_duration_sec=5.0,
        bpm=90.0,
        spectral_centroid_mean=1500.0,
        motion_mean=2.0,
        saturation_mean=0.3,
        brightness_mean=0.4,
        lab_mean_a=-10.0,
        lab_mean_b=-10.0,
        contrast_scale=1.4,
        cut_rhythm_class="moderate",
        motion_class="gentle",
        mood="cool-blue",
    )
    tag_fv = StyleFeatureVector(
        avg_shot_duration_sec=1.5,
        bpm=140.0,
        spectral_centroid_mean=3500.0,
        motion_mean=10.0,
        saturation_mean=0.9,
        brightness_mean=0.7,
        lab_mean_a=15.0,
        lab_mean_b=15.0,
        contrast_scale=1.2,
        cut_rhythm_class="music-video",
        motion_class="dynamic",
        mood="vibrant-pop",
    )
    cg = StyleTransfer.MOOD_PROFILES["cool-blue"]
    sub = SubtitleStyleProfile(
        animation="fade",
        font_size_scale=0.8,
        color_hex="#AABBCC",
        outline_weight=1.0,
        timing_lead_frames=0,
    )
    arch_cg = StyleTransfer.MOOD_PROFILES["neon-noir"]
    arch = StyleArchetype(
        archetype_id="arch-neon",
        label="Neon",
        sample_count=4,
        centroid_features=fv,
        color_grade=arch_cg,
        subtitle_style=sub,
        confidence=0.8,
    )
    return CreativeTrendProfile(
        updated_at=datetime.now(timezone.utc),
        total_observations=4,
        positive_observations=4,
        global_centroid=fv,
        recommended_color_grade=cg,
        recommended_subtitle_style=sub,
        archetypes=[arch],
        tag_centroids={"hype": tag_fv},
    )


class TestTrendBlending:
    def test_baseline_identical_when_trend_none_or_zero(self, fixture_reference_analysis):
        """VEAS-05 #10: trend_profile=None or weight<=0.0 matches baseline identically."""
        st = StyleTransfer()
        base_c, base_s = st.derive_style(fixture_reference_analysis)
        none_c, none_s = st.derive_style(fixture_reference_analysis, trend_profile=None)
        zero_c, zero_s = st.derive_style(
            fixture_reference_analysis, trend_profile=_make_trend_profile(), trend_blend_weight=0.0
        )
        assert (none_c, none_s) == (base_c, base_s)
        assert (zero_c, zero_s) == (base_c, base_s)

    def test_blend_continuous_and_discrete_tie_break(self, fixture_reference_analysis):
        """VEAS-05 #11: Continuous interpolation and discrete tie-break at weight=0.5 vs >0.5."""
        st = StyleTransfer()
        trend = _make_trend_profile()
        ref_c, ref_s = st.derive_style(fixture_reference_analysis)

        # w=0.5 keeps reference discrete fields
        c_half, s_half = st.derive_style(
            fixture_reference_analysis, trend_profile=trend, trend_blend_weight=0.5
        )
        assert c_half.mood == ref_c.mood
        assert s_half.animation == ref_s.animation
        assert c_half.saturation_scale == pytest.approx(
            0.5 * ref_c.saturation_scale + 0.5 * trend.recommended_color_grade.saturation_scale
        )

        # w=0.51 switches discrete fields to trend
        c_over, s_over = st.derive_style(
            fixture_reference_analysis, trend_profile=trend, trend_blend_weight=0.51
        )
        assert c_over.mood == trend.recommended_color_grade.mood
        assert s_over.animation == trend.recommended_subtitle_style.animation

        # tag override
        c_tag, _ = st.derive_style(
            fixture_reference_analysis, trend_profile=trend, trend_blend_weight=0.8, tag="hype"
        )
        assert c_tag.mood == "vibrant-pop"

    def test_derive_from_trend_modes(self):
        """VEAS-05 #12: derive_from_trend default, archetype_id, tag, and unknown fallback."""
        st = StyleTransfer()
        trend = _make_trend_profile()

        c_def, _ = st.derive_from_trend(trend)
        assert c_def == trend.recommended_color_grade

        c_arch, _ = st.derive_from_trend(trend, archetype_id="arch-neon")
        assert c_arch.mood == "neon-noir"

        c_tag, _ = st.derive_from_trend(trend, tag="hype")
        assert c_tag.mood == "vibrant-pop"

        c_unk, _ = st.derive_from_trend(trend, archetype_id="missing")
        assert c_unk == trend.recommended_color_grade

    def test_blend_target_shot_duration(self):
        """VEAS-05 #13: blend_target_shot_duration with None, global, and tag centroid."""
        st = StyleTransfer()
        trend = _make_trend_profile()

        assert st.blend_target_shot_duration(2.0, trend_profile=None) == pytest.approx(2.0)
        assert st.blend_target_shot_duration(
            2.0, trend_profile=trend, trend_blend_weight=0.5
        ) == pytest.approx(3.5)
        assert st.blend_target_shot_duration(
            2.0, trend_profile=trend, trend_blend_weight=0.5, tag="hype"
        ) == pytest.approx(1.75)

    def test_resolve_mood_lut_all_profiles(self, tmp_path):
        """VEAS-06 #13: All 8 MOOD_PROFILES resolve to real .cube files in tmp_path."""
        st = StyleTransfer()
        luts_root = tmp_path / "luts"
        for mood_key in st.MOOD_PROFILES:
            cube_path, warning = st.resolve_mood_lut(mood_key, luts_root=luts_root)
            assert cube_path.exists()
            assert cube_path.suffix == ".cube"
            assert "LUT_3D_SIZE 33" in cube_path.read_text(encoding="utf-8")
            assert warning is None


def test_design_moody_grade_three_luma_tiers_and_qc_bounds() -> None:
    """VEAS-01 #3C: 3-tier colorimetric moody grade and QC bound validation."""
    from veas.models.creative import ClipColorMetrics

    st = StyleTransfer()

    bright = st.design_moody_grade(
        ClipColorMetrics(
            mean_luma=155.0, p5_luma=20.0, p95_luma=215.0, luma_spread=195.0, mean_sat=110.0, p95_sat=180.0
        )
    )
    assert bright.category == "bright_high_luma"
    assert bright.brightness == pytest.approx(-0.065)
    assert bright.contrast == pytest.approx(0.9)
    assert bright.saturation == pytest.approx(0.79)
    assert "curves=all='0/0.04 0.5/0.48 1/0.89'" in bright.ffmpeg_filter
    assert "rs=-0.02:gs=0.0:bs=0.04:rm=-0.01" in bright.ffmpeg_filter

    mid = st.design_moody_grade(
        ClipColorMetrics(
            mean_luma=110.0, p5_luma=15.0, p95_luma=190.0, luma_spread=175.0, mean_sat=72.5, p95_sat=140.0
        )
    )
    assert mid.category == "balanced_mid_luma"
    assert mid.brightness == pytest.approx(-0.03)
    assert mid.contrast == pytest.approx(0.93)
    assert mid.saturation == pytest.approx(0.84)
    assert "curves=all='0/0.045 0.5/0.49 1/0.91'" in mid.ffmpeg_filter

    dark = st.design_moody_grade(
        ClipColorMetrics(
            mean_luma=45.0, p5_luma=12.0, p95_luma=102.0, luma_spread=90.0, mean_sat=72.5, p95_sat=130.0
        )
    )
    assert dark.category == "dark_night_indoor"
    assert dark.brightness == pytest.approx(0.01)
    assert dark.contrast == pytest.approx(0.945)
    assert dark.saturation == pytest.approx(0.87)
    assert "curves=all='0/0.055 0.25/0.27 0.5/0.51 1/0.93'" in dark.ffmpeg_filter

    assert (
        st.validate_moody_grade_bounds(
            post_p5_luma=12.0,
            post_p95_luma=230.0,
            shadow_crushing_ratio=0.001,
            highlight_clipping_ratio=0.002,
        )
        == []
    )
    violations = st.validate_moody_grade_bounds(
        post_p5_luma=8.0,
        post_p95_luma=248.0,
        shadow_crushing_ratio=0.01,
        highlight_clipping_ratio=0.01,
    )
    assert len(violations) == 4


def test_analyze_clip_color_metrics_mocked(monkeypatch, tmp_path: Path) -> None:
    """VEAS-01 #3C: analyze_clip_color_metrics decodes sampled PNGs and builds ClipColorMetrics."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    img_arr = np.full((8, 8, 3), 128, dtype=np.uint8)
    img_arr[:, :4, 0] = 200
    Image.fromarray(img_arr).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    cmds = []

    def fake_check_output(cmd, **_kw):
        if "-filters" in cmd:
            return "Filters:\n ... colorspace V->V\n"
        cmds.append(cmd)
        return png_bytes

    monkeypatch.setattr("subprocess.check_output", fake_check_output)
    metrics = StyleTransfer().analyze_clip_color_metrics(
        tmp_path / "hdr.mov",
        in_point_sec=1.0,
        out_point_sec=5.0,
        transpose=1,
        is_hdr=True,
    )
    assert len(cmds) == 3
    assert "-display_rotation:v:0" in cmds[0]
    assert "transpose=1" in " ".join(cmds[0])
    assert "colorspace=all=bt709:iall=bt2020:fast=0" in " ".join(cmds[0])
    assert metrics.mean_luma > 100.0
    assert metrics.mean_sat > 0.0
