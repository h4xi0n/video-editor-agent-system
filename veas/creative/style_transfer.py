"""Colour grade and subtitle style derivation from reference creative fingerprints."""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from veas.creative.lut_manager import LutError, LutManager
from veas.models.creative import (
    AudioProfile,
    ClipColorMetrics,
    ColorGradeProfile,
    CreativeTrendProfile,
    DominantPalette,
    LumaCategory,
    MoodyGradeSpec,
    MotionProfile,
    ReferenceAnalysis,
    StyleFeatureVector,
    SubtitleStyleProfile,
)
from veas.utils.hardware import build_hdr_to_sdr_filter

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
        self,
        reference: ReferenceAnalysis,
        trend_profile: Optional[CreativeTrendProfile] = None,
        trend_blend_weight: float = 0.30,
        tag: Optional[str] = None,
    ) -> Tuple[ColorGradeProfile, SubtitleStyleProfile]:
        """Derive both style profiles from a ReferenceAnalysis, optionally blended with trends."""
        mood_key = self.match_mood(reference.palette, reference.audio)
        ref_color = self.MOOD_PROFILES[mood_key]
        ref_sub = self.select_subtitle_style(reference.motion, reference.audio)

        if trend_profile is None or trend_blend_weight <= 0.0:
            return ref_color, ref_sub

        w = float(np.clip(trend_blend_weight, 0.0, 1.0))
        trend_color, trend_sub = self.derive_from_trend(trend_profile, tag=tag)

        blended_color = ColorGradeProfile(
            mood=trend_color.mood if w > 0.5 else ref_color.mood,
            shadows_rgb=tuple(
                (1.0 - w) * ref_color.shadows_rgb[i] + w * trend_color.shadows_rgb[i]
                for i in range(3)
            ),  # type: ignore[arg-type]
            midtones_rgb=tuple(
                (1.0 - w) * ref_color.midtones_rgb[i] + w * trend_color.midtones_rgb[i]
                for i in range(3)
            ),  # type: ignore[arg-type]
            highlights_rgb=tuple(
                (1.0 - w) * ref_color.highlights_rgb[i] + w * trend_color.highlights_rgb[i]
                for i in range(3)
            ),  # type: ignore[arg-type]
            saturation_scale=(1.0 - w) * ref_color.saturation_scale
            + w * trend_color.saturation_scale,
            contrast_scale=(1.0 - w) * ref_color.contrast_scale + w * trend_color.contrast_scale,
            lut_name=trend_color.lut_name if w > 0.5 else ref_color.lut_name,
        )

        blended_sub = SubtitleStyleProfile(
            animation=trend_sub.animation if w > 0.5 else ref_sub.animation,
            font_size_scale=(1.0 - w) * ref_sub.font_size_scale + w * trend_sub.font_size_scale,
            color_hex=trend_sub.color_hex if w > 0.5 else ref_sub.color_hex,
            outline_weight=(1.0 - w) * ref_sub.outline_weight + w * trend_sub.outline_weight,
            timing_lead_frames=int(
                round((1.0 - w) * ref_sub.timing_lead_frames + w * trend_sub.timing_lead_frames)
            ),
        )
        return blended_color, blended_sub

    def derive_from_trend(
        self,
        trend_profile: CreativeTrendProfile,
        archetype_id: Optional[str] = None,
        tag: Optional[str] = None,
    ) -> Tuple[ColorGradeProfile, SubtitleStyleProfile]:
        """Synthesize (ColorGradeProfile, SubtitleStyleProfile) directly from learned trends."""
        if archetype_id is not None:
            for arch in trend_profile.archetypes:
                if arch.archetype_id == archetype_id:
                    return arch.color_grade, arch.subtitle_style

        if tag is not None and tag in trend_profile.tag_centroids:
            centroid = trend_profile.tag_centroids[tag]
            return self._profiles_from_centroid(centroid, trend_profile.recommended_color_grade)

        return trend_profile.recommended_color_grade, trend_profile.recommended_subtitle_style

    def blend_target_shot_duration(
        self,
        reference_avg_sec: float,
        trend_profile: Optional[CreativeTrendProfile] = None,
        trend_blend_weight: float = 0.30,
        tag: Optional[str] = None,
    ) -> float:
        """Blend reference shot duration with learned trend centroid shot duration."""
        if trend_profile is None or trend_blend_weight <= 0.0:
            return float(reference_avg_sec)

        w = float(np.clip(trend_blend_weight, 0.0, 1.0))
        centroid = (
            trend_profile.tag_centroids.get(tag, trend_profile.global_centroid)
            if tag
            else trend_profile.global_centroid
        )
        return float((1.0 - w) * reference_avg_sec + w * centroid.avg_shot_duration_sec)

    def _profiles_from_centroid(
        self,
        centroid: StyleFeatureVector,
        fallback_color: ColorGradeProfile,
    ) -> Tuple[ColorGradeProfile, SubtitleStyleProfile]:
        mood_key = centroid.mood if centroid.mood in self.MOOD_PROFILES else fallback_color.mood
        base = self.MOOD_PROFILES[mood_key]
        color_grade = ColorGradeProfile(
            mood=base.mood,
            shadows_rgb=base.shadows_rgb,
            midtones_rgb=base.midtones_rgb,
            highlights_rgb=base.highlights_rgb,
            saturation_scale=base.saturation_scale,
            contrast_scale=centroid.contrast_scale,
            lut_name=base.lut_name,
        )
        motion = MotionProfile(
            mean_magnitude=centroid.motion_mean,
            peak_magnitude=centroid.motion_mean,
            motion_class=centroid.motion_class,
        )
        audio = AudioProfile(
            bpm=centroid.bpm,
            beat_times=[],
            spectral_centroid_mean=centroid.spectral_centroid_mean,
            zcr_mean=0.0,
            energy_envelope=[],
            tempo_stability=0.0,
        )
        subtitle_style = self.select_subtitle_style(motion, audio)
        return color_grade, subtitle_style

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
            out[..., ch] = (
                np.clip(interp_vals[bin_idx], 0, 255)
                .astype(np.uint8)
                .reshape(target_frame.shape[:2])
            )
        return out

    def resolve_mood_lut(
        self,
        mood_or_profile: str | ColorGradeProfile,
        *,
        luts_root: Optional[Path] = None,
        allow_fetch: bool = False,
    ) -> Tuple[Path, Optional[str]]:
        """Resolve a mood name or ColorGradeProfile to a real `.cube` file on disk.

        Checks personal/OSS LUT caches first (and optionally fetches if `allow_fetch=True`),
        falling back to offline 33³ `.cube` synthesis under `.veas/luts/generated/`.
        """
        if isinstance(mood_or_profile, str):
            if mood_or_profile not in self.MOOD_PROFILES:
                raise ValueError(f"Unknown mood profile: {mood_or_profile!r}")
            profile = self.MOOD_PROFILES[mood_or_profile]
        else:
            profile = mood_or_profile

        manager = LutManager(luts_root=luts_root)
        if profile.lut_name:
            try:
                entry, warning = manager.resolve_lut(
                    lut_name=profile.lut_name,
                    allow_fetch=allow_fetch,
                )
                if entry.local_path is not None:
                    return entry.local_path, warning
            except LutError:
                pass

        return manager.generate_mood_cube(profile), None

    @staticmethod
    def _lerp(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
        t = max(0.0, min(1.0, (x - x0) / (x1 - x0))) if x1 != x0 else 0.5
        return y0 + t * (y1 - y0)

    def analyze_clip_color_metrics(
        self,
        video_path: Path,
        *,
        in_point_sec: float = 0.0,
        out_point_sec: Optional[float] = None,
        transpose: Optional[int] = None,
        disable_autorotate: bool = False,
        is_hdr: bool = False,
        sample_fractions: Tuple[float, ...] = (0.2, 0.5, 0.8),
        ffmpeg_bin: Optional[str] = None,
    ) -> ClipColorMetrics:
        """Sample representative clip frames and compute luma/saturation metrics."""
        bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
        end_sec = out_point_sec
        if end_sec is None:
            ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
            try:
                dur_out = subprocess.check_output(
                    [
                        ffprobe_bin,
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "default=nokey=1:noprint_wrappers=1",
                        str(video_path),
                    ],
                    text=True,
                    timeout=5,
                ).strip()
                end_sec = float(dur_out) if dur_out else in_point_sec + 1.0
            except Exception:
                end_sec = in_point_sec + 1.0

        span = max(0.0, float(end_sec) - float(in_point_sec))
        vf_parts: List[str] = []
        if transpose is not None:
            vf_parts.append(f"transpose={int(transpose)}")
        if is_hdr:
            vf_parts.append(build_hdr_to_sdr_filter(ffmpeg_bin=bin_path))
        vf_parts.append("scale=540:-2")
        vf_parts.append("format=rgb24")
        vf_expr = ",".join(vf_parts)

        lumas: List[np.ndarray] = []
        sats: List[np.ndarray] = []
        for frac in sample_fractions:
            ts = float(in_point_sec) + float(frac) * span
            cmd = [bin_path, "-y", "-v", "error", "-ss", f"{ts:.3f}"]
            if disable_autorotate or transpose is not None:
                cmd.extend(["-display_rotation:v:0", "0"])
            cmd.extend(
                [
                    "-i",
                    str(video_path),
                    "-vf",
                    vf_expr,
                    "-frames:v",
                    "1",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "pipe:1",
                ]
            )
            png_bytes = subprocess.check_output(cmd)
            if not png_bytes:
                continue
            from PIL import Image  # type: ignore[import-not-found]

            rgb = np.asarray(Image.open(io.BytesIO(png_bytes)).convert("RGB"), dtype=np.float32)
            gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
            c_max = rgb.max(axis=-1)
            c_min = rgb.min(axis=-1)
            sat = np.where(c_max > 0.0, ((c_max - c_min) / np.maximum(c_max, 1e-6)) * 255.0, 0.0)
            lumas.append(gray.ravel())
            sats.append(sat.ravel())

        if not lumas:
            raise RuntimeError(f"Failed to sample frames from {video_path} for color metrics")

        all_luma = np.concatenate(lumas)
        all_sat = np.concatenate(sats)
        p5 = float(np.percentile(all_luma, 5))
        p95 = float(np.percentile(all_luma, 95))
        return ClipColorMetrics(
            mean_luma=round(float(np.mean(all_luma)), 2),
            p5_luma=round(p5, 2),
            p95_luma=round(p95, 2),
            luma_spread=round(p95 - p5, 2),
            mean_sat=round(float(np.mean(all_sat)), 2),
            p95_sat=round(float(np.percentile(all_sat, 95)), 2),
        )

    def design_moody_grade(self, metrics: ClipColorMetrics) -> MoodyGradeSpec:
        """Compute per-clip 3-tier colorimetric moody grade (eq -> curves -> colorbalance)."""
        mean_y = metrics.mean_luma
        spread = metrics.luma_spread
        mean_s = metrics.mean_sat

        cat: LumaCategory
        if mean_y > 135.0:
            cat = "bright_high_luma"
            brightness = round(self._lerp(mean_y, 135.0, 175.0, -0.05, -0.08), 3)
            contrast = round(self._lerp(spread, 170.0, 220.0, 0.92, 0.88), 3)
            saturation = (
                round(self._lerp(mean_s, 90.0, 130.0, 0.82, 0.76), 3) if mean_s > 90.0 else 0.85
            )
            curves_filter = "curves=all='0/0.04 0.5/0.48 1/0.89'"
            cb_filter = (
                "colorbalance=rs=-0.02:gs=0.0:bs=0.04:"
                "rm=-0.01:gm=0.0:bm=0.02:rh=0.02:gh=0.01:bh=-0.02"
            )
        elif mean_y >= 85.0:
            cat = "balanced_mid_luma"
            brightness = round(self._lerp(mean_y, 85.0, 135.0, -0.02, -0.04), 3)
            contrast = round(self._lerp(spread, 140.0, 210.0, 0.95, 0.91), 3)
            saturation = round(self._lerp(mean_s, 25.0, 120.0, 0.88, 0.80), 3)
            curves_filter = "curves=all='0/0.045 0.5/0.49 1/0.91'"
            cb_filter = "colorbalance=rs=-0.02:gs=0.01:bs=0.03:rh=0.02:gh=0.01:bh=-0.01"
        else:
            cat = "dark_night_indoor"
            brightness = round(self._lerp(mean_y, 5.0, 85.0, 0.02, 0.0), 3)
            contrast = round(self._lerp(spread, 30.0, 150.0, 0.96, 0.93), 3)
            saturation = round(self._lerp(mean_s, 20.0, 125.0, 0.90, 0.84), 3)
            curves_filter = "curves=all='0/0.055 0.25/0.27 0.5/0.51 1/0.93'"
            cb_filter = "colorbalance=rs=-0.01:gs=0.0:bs=0.03:rh=0.02:gh=0.01:bh=-0.01"

        eq_filter = f"eq=contrast={contrast}:saturation={saturation}:brightness={brightness}"
        ffmpeg_filter = f"{eq_filter},{curves_filter},{cb_filter}"
        return MoodyGradeSpec(
            category=cat,
            brightness=brightness,
            contrast=contrast,
            saturation=saturation,
            eq_filter=eq_filter,
            curves_filter=curves_filter,
            colorbalance_filter=cb_filter,
            ffmpeg_filter=ffmpeg_filter,
        )

    @staticmethod
    def validate_moody_grade_bounds(
        post_p5_luma: float,
        post_p95_luma: float,
        shadow_crushing_ratio: float,
        highlight_clipping_ratio: float,
    ) -> List[str]:
        """Validate post-grade luma bounds, returning violation messages (empty if valid)."""
        violations: List[str] = []
        if post_p5_luma < 10.0:
            violations.append(f"post_p5_luma={post_p5_luma:.2f} < 10.0")
        if post_p95_luma > 245.0:
            violations.append(f"post_p95_luma={post_p95_luma:.2f} > 245.0")
        if shadow_crushing_ratio > 0.005:
            violations.append(f"shadow_crushing_ratio={shadow_crushing_ratio:.5f} > 0.005")
        if highlight_clipping_ratio > 0.005:
            violations.append(f"highlight_clipping_ratio={highlight_clipping_ratio:.5f} > 0.005")
        return violations
