"""Colour grade and subtitle style derivation from reference creative fingerprints."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

from veas.models.creative import (
    AudioProfile,
    ColorGradeProfile,
    DominantPalette,
    MotionProfile,
    ReferenceAnalysis,
    SubtitleStyleProfile,
)

try:
    from skimage.exposure import match_histograms
except ImportError:
    match_histograms = None  # type: ignore[assignment]


class StyleTransfer:
    """Derives prescriptive ColorGradeProfile and SubtitleStyleProfile from reference analysis."""

    MOOD_PROFILES: Dict[str, ColorGradeProfile] = {
        "golden-hour": ColorGradeProfile(
            mood="golden-hour",
            shadows_rgb=(0.05, 0.03, 0.00),
            midtones_rgb=(1.05, 0.98, 0.85),
            highlights_rgb=(1.15, 1.08, 0.90),
            saturation_scale=1.15,
            contrast_scale=1.08,
            lut_name="golden_hour.cube",
        ),
        "neon-noir": ColorGradeProfile(
            mood="neon-noir",
            shadows_rgb=(0.00, 0.00, 0.08),
            midtones_rgb=(0.90, 0.90, 1.10),
            highlights_rgb=(0.95, 0.80, 1.20),
            saturation_scale=1.30,
            contrast_scale=1.20,
            lut_name="neon_noir.cube",
        ),
        "desaturated-drama": ColorGradeProfile(
            mood="desaturated-drama",
            shadows_rgb=(0.02, 0.02, 0.02),
            midtones_rgb=(0.95, 0.95, 0.95),
            highlights_rgb=(1.0, 1.0, 1.0),
            saturation_scale=0.60,
            contrast_scale=1.25,
            lut_name="desaturated_drama.cube",
        ),
        "vibrant-pop": ColorGradeProfile(
            mood="vibrant-pop",
            shadows_rgb=(0.02, 0.01, 0.03),
            midtones_rgb=(1.00, 1.02, 1.00),
            highlights_rgb=(1.10, 1.08, 1.05),
            saturation_scale=1.40,
            contrast_scale=1.05,
            lut_name="vibrant_pop.cube",
        ),
        "cool-tech": ColorGradeProfile(
            mood="cool-tech",
            shadows_rgb=(0.00, 0.01, 0.05),
            midtones_rgb=(0.92, 0.95, 1.08),
            highlights_rgb=(0.90, 0.95, 1.10),
            saturation_scale=0.90,
            contrast_scale=1.10,
            lut_name="cool_tech.cube",
        ),
        "warm-analog": ColorGradeProfile(
            mood="warm-analog",
            shadows_rgb=(0.04, 0.02, 0.00),
            midtones_rgb=(1.05, 1.00, 0.92),
            highlights_rgb=(1.08, 1.02, 0.88),
            saturation_scale=0.95,
            contrast_scale=0.95,
            lut_name="warm_analog.cube",
        ),
        "cool-blue": ColorGradeProfile(
            mood="cool-blue",
            shadows_rgb=(0.00, 0.02, 0.06),
            midtones_rgb=(0.90, 0.95, 1.10),
            highlights_rgb=(0.88, 0.94, 1.12),
            saturation_scale=0.85,
            contrast_scale=1.08,
            lut_name="cool_blue.cube",
        ),
        "neutral": ColorGradeProfile(
            mood="neutral",
            shadows_rgb=(0.0, 0.0, 0.0),
            midtones_rgb=(1.0, 1.0, 1.0),
            highlights_rgb=(1.0, 1.0, 1.0),
            saturation_scale=1.0,
            contrast_scale=1.0,
            lut_name="neutral.cube",
        ),
    }

    def derive_style(
        self, reference: ReferenceAnalysis
    ) -> Tuple[ColorGradeProfile, SubtitleStyleProfile]:
        """Derive both style profiles from a ReferenceAnalysis."""
        mood_key = self.match_mood(reference.palette, reference.audio)
        color_profile = self.MOOD_PROFILES[mood_key]
        subtitle_profile = self.select_subtitle_style(reference.motion, reference.audio)
        return color_profile, subtitle_profile

    def match_mood(self, palette: DominantPalette, audio: AudioProfile) -> str:
        """Select mood key from palette temperature, brightness, saturation, and BPM."""
        sat = palette.saturation_mean
        bright = palette.brightness_mean
        bpm = audio.bpm

        if palette.lab_centroids:
            mean_a = float(np.mean([c[1] for c in palette.lab_centroids]))
            mean_b = float(np.mean([c[2] for c in palette.lab_centroids]))
        else:
            mean_a = 0.0
            mean_b = 0.0

        if sat > 0.7 and bpm > 120.0:
            return "vibrant-pop"
        if bright < 0.3 and sat > 0.5:
            return "neon-noir"
        if bright < 0.4 and sat < 0.3:
            return "desaturated-drama"
        if mean_a > 5.0 and bright >= 0.6:
            return "golden-hour"
        if mean_a > 5.0 and bright < 0.6:
            return "warm-analog"
        if mean_b < -5.0 and sat >= 0.4:
            return "cool-tech"
        if mean_b < -5.0 and sat < 0.4:
            return "cool-blue"
        return "neutral"

    def select_subtitle_style(
        self,
        motion: MotionProfile,
        audio: Optional[AudioProfile] = None,
    ) -> SubtitleStyleProfile:
        """Select subtitle animation and styling from motion class and audio tempo."""
        bpm = audio.bpm if audio is not None else 120.0

        if motion.motion_class == "frantic":
            return SubtitleStyleProfile(
                animation="kinetic-bounce",
                font_size_scale=1.1,
                color_hex="#FFFFFF",
                outline_weight=2.5,
                timing_lead_frames=3,
            )
        if motion.motion_class == "dynamic":
            animation = "word-reveal" if bpm > 90.0 else "kinetic-bounce"
            return SubtitleStyleProfile(
                animation=animation,
                font_size_scale=1.0,
                color_hex="#FFFFFF",
                outline_weight=2.0,
                timing_lead_frames=2,
            )
        if motion.motion_class == "gentle":
            return SubtitleStyleProfile(
                animation="fade",
                font_size_scale=0.9,
                color_hex="#F5F5F5",
                outline_weight=1.5,
                timing_lead_frames=1,
            )
        # static
        return SubtitleStyleProfile(
            animation="fade",
            font_size_scale=0.9,
            color_hex="#F0F0F0",
            outline_weight=1.0,
            timing_lead_frames=0,
        )

    @staticmethod
    def apply_histogram_match_lut(
        reference_frame: np.ndarray, target_frame: np.ndarray
    ) -> np.ndarray:
        """Apply histogram-matching colour transfer from reference_frame to target_frame."""
        if match_histograms is not None:
            matched = match_histograms(target_frame, reference_frame, channel_axis=-1)
            return np.clip(matched, 0, 255).astype(np.uint8)

        # Pure-NumPy per-channel CDF histogram matching fallback
        out = np.empty_like(target_frame, dtype=np.uint8)
        for ch in range(target_frame.shape[-1]):
            src = target_frame[..., ch].ravel()
            ref = reference_frame[..., ch].ravel()
            _, bin_idx, s_counts = np.unique(src, return_inverse=True, return_counts=True)
            r_values, r_counts = np.unique(ref, return_counts=True)
            s_quantiles = np.cumsum(s_counts).astype(np.float64) / src.size
            r_quantiles = np.cumsum(r_counts).astype(np.float64) / ref.size
            interp_vals = np.interp(s_quantiles, r_quantiles, r_values)
            out[..., ch] = np.clip(interp_vals[bin_idx], 0, 255).astype(np.uint8).reshape(
                target_frame.shape[:2]
            )
        return out
