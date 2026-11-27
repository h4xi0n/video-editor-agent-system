"""Unit tests for StyleTransfer."""

import numpy as np
import pytest

from veas.creative.style_transfer import StyleTransfer
from veas.models.creative import (
    AudioProfile,
    ColorGradeProfile,
    DominantPalette,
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
