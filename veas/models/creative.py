"""Pydantic v2 domain models for creative intelligence analysis artifacts."""

from __future__ import annotations

import re
from typing import List, Literal, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _validate_hex_color(value: str) -> str:
    """Validate that a string is a 6-digit hex color (#RRGGBB)."""
    if not _HEX_COLOR_RE.match(value):
        raise ValueError(f"Invalid hex color '{value}': expected #RRGGBB format")
    return value


# ---------------------------------------------------------------------------
# Low-level building blocks
# ---------------------------------------------------------------------------


class DominantPalette(BaseModel):
    """K-means color palette extracted from a set of video frames."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hex_colors: List[str] = Field(
        description="Hex color strings (#RRGGBB) for each cluster centroid, length == k"
    )
    lab_centroids: List[List[float]] = Field(
        description="CIELAB centroid coordinates [[L, a, b], ...] for perceptual distance calc"
    )
    saturation_mean: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Mean HSV saturation across all sampled pixels [0.0–1.0]",
    )
    brightness_mean: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Mean HSV value (brightness) across all sampled pixels [0.0–1.0]",
    )

    @field_validator("hex_colors")
    @classmethod
    def validate_hex_colors(cls, v: List[str]) -> List[str]:
        return [_validate_hex_color(c) for c in v]


class AudioProfile(BaseModel):
    """Librosa-derived acoustic fingerprint for a video's audio track."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bpm: float = Field(
        ...,
        gt=0.0,
        le=400.0,
        description="Estimated beats per minute (librosa.beat.beat_track)",
    )
    beat_times: List[float] = Field(
        description="Timestamps in seconds of detected beat onsets"
    )
    spectral_centroid_mean: float = Field(
        ...,
        ge=0.0,
        description="Mean spectral centroid in Hz — proxy for audio 'brightness'",
    )
    zcr_mean: float = Field(
        ...,
        ge=0.0,
        description="Mean zero-crossing rate — proxy for percussiveness / noise floor",
    )
    energy_envelope: List[float] = Field(
        description="RMS energy envelope sampled at 10 Hz across the full track"
    )
    tempo_stability: float = Field(
        ...,
        ge=0.0,
        description="Standard deviation of inter-beat intervals (lower = more stable)",
    )

    @field_validator("beat_times")
    @classmethod
    def validate_beat_times_sorted(cls, v: List[float]) -> List[float]:
        if v != sorted(v):
            raise ValueError("beat_times must be sorted in monotonically non-decreasing order")
        return v


class MotionProfile(BaseModel):
    """FFmpeg mestimate-derived motion magnitude characterization."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mean_magnitude: float = Field(
        ...,
        ge=0.0,
        description="Mean optical-flow magnitude across all frames",
    )
    peak_magnitude: float = Field(
        ...,
        ge=0.0,
        description="90th-percentile optical-flow magnitude (robust peak)",
    )
    motion_class: Literal["static", "gentle", "dynamic", "frantic"] = Field(
        description=(
            "Classified motion tier: "
            "static <1.0, gentle 1.0–5.0, dynamic 5.0–15.0, frantic >15.0"
        )
    )

    @model_validator(mode="after")
    def validate_peak_gte_mean(self) -> MotionProfile:
        if self.peak_magnitude < self.mean_magnitude:
            raise ValueError(
                f"peak_magnitude ({self.peak_magnitude}) must be >= mean_magnitude ({self.mean_magnitude})"
            )
        return self


# ---------------------------------------------------------------------------
# Shot-level analysis
# ---------------------------------------------------------------------------


class ShotBoundary(BaseModel):
    """A single detected shot with timing and palette metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    duration_sec: float = Field(..., gt=0.0)
    dominant_palette: DominantPalette

    @model_validator(mode="after")
    def validate_timing_consistency(self) -> ShotBoundary:
        if self.start_sec >= self.end_sec:
            raise ValueError(
                f"start_sec ({self.start_sec}) must be strictly less than end_sec ({self.end_sec})"
            )
        expected = self.end_sec - self.start_sec
        if abs(self.duration_sec - expected) >= 0.01:
            raise ValueError(
                f"duration_sec ({self.duration_sec}) must match end_sec - start_sec ({expected:.4f})"
            )
        return self


# ---------------------------------------------------------------------------
# Top-level reference analysis result
# ---------------------------------------------------------------------------


class ReferenceAnalysis(BaseModel):
    """Complete creative fingerprint extracted from a reference video clip."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: str = Field(description="Absolute path to the reference video file")
    duration_sec: float = Field(..., gt=0.0)
    shot_boundaries: List[ShotBoundary]
    audio: AudioProfile
    motion: MotionProfile
    palette: DominantPalette = Field(
        description="Aggregate palette across all sampled frames"
    )
    avg_shot_duration_sec: float = Field(
        ...,
        gt=0.0,
        description="Mean shot duration — primary pacing signal",
    )
    cut_rhythm_class: Literal["slow", "moderate", "fast", "music-video"] = Field(
        description=(
            "Classified cut rhythm: "
            "slow >8s, moderate 4–8s, fast 2–4s, music-video <2s"
        )
    )


# ---------------------------------------------------------------------------
# Pacing map
# ---------------------------------------------------------------------------


class PacingSegment(BaseModel):
    """A contiguous timeline segment with prescribed cut points and energy level."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    cut_points: List[float] = Field(
        description="Absolute timestamps (seconds) where cuts should occur in this segment"
    )
    rhythm_pattern: str = Field(
        description="Named rhythm pattern key (e.g. 'music-video', 'cinematic')"
    )
    energy_level: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Normalised energy level for this segment [0.0–1.0]",
    )

    @property
    def duration_sec(self) -> float:
        """Duration of this pacing segment in seconds."""
        return self.end_sec - self.start_sec


class PacingMap(BaseModel):
    """Full pacing schedule for an assembled edit, derived from reference analysis."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segments: List[PacingSegment] = Field(..., min_length=1)
    total_duration_sec: float = Field(..., gt=0.0)
    beat_aligned: bool = Field(
        description="True when cut_points are snapped to beat_times from AudioProfile"
    )
    bpm: float = Field(..., gt=0.0, le=400.0)


# ---------------------------------------------------------------------------
# Style profiles
# ---------------------------------------------------------------------------


class ColorGradeProfile(BaseModel):
    """Prescriptive color grade derived from reference palette and audio mood."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mood: Literal[
        "golden-hour",
        "neon-noir",
        "desaturated-drama",
        "vibrant-pop",
        "cool-tech",
        "warm-analog",
        "cool-blue",
        "neutral",
    ]
    shadows_rgb: Tuple[float, float, float] = Field(
        description="RGB lift values for shadow tonal range [0.0–1.0 each]"
    )
    midtones_rgb: Tuple[float, float, float] = Field(
        description="RGB gamma values for midtone tonal range"
    )
    highlights_rgb: Tuple[float, float, float] = Field(
        description="RGB gain values for highlight tonal range"
    )
    saturation_scale: float = Field(
        ...,
        ge=0.0,
        description="Global saturation multiplier (1.0 = unchanged)",
    )
    contrast_scale: float = Field(
        ...,
        ge=0.0,
        description="Global contrast multiplier applied before LUT (1.0 = unchanged)",
    )
    lut_name: str = Field(
        description="Filename of the .cube LUT to apply, located in veas/creative/luts/"
    )


class SubtitleStyleProfile(BaseModel):
    """Kinetic subtitle burn-in style derived from motion and audio profiles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    animation: Literal[
        "word-reveal", "fade", "kinetic-bounce", "typewriter", "none"
    ]
    font_size_scale: float = Field(
        ...,
        gt=0.0,
        description="Relative font size multiplier against base 48pt (1.0 = 48pt)",
    )
    color_hex: str = Field(description="Subtitle text color as #RRGGBB")
    outline_weight: float = Field(
        ...,
        ge=0.0,
        description="Stroke weight in points (0 = no outline)",
    )
    timing_lead_frames: int = Field(
        ...,
        ge=0,
        description="Frames before word onset to begin reveal animation",
    )

    @field_validator("color_hex")
    @classmethod
    def validate_color_hex(cls, v: str) -> str:
        return _validate_hex_color(v)


# ---------------------------------------------------------------------------
# Composite creative style profile
# ---------------------------------------------------------------------------


class CreativeStyleProfile(BaseModel):
    """Full creative style profile emitted after reference analysis — primary handoff artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference_analysis: ReferenceAnalysis
    pacing_map: PacingMap
    color_grade: ColorGradeProfile
    subtitle_style: SubtitleStyleProfile
    director_notes: str = Field(
        description="Human-readable cinematographic notes derived for the Director agent"
    )
