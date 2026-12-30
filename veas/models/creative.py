"""Pydantic v2 domain models for creative intelligence analysis artifacts."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple, Union

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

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
    beat_times: List[float] = Field(description="Timestamps in seconds of detected beat onsets")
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
            "Classified motion tier: static <1.0, gentle 1.0–5.0, dynamic 5.0–15.0, frantic >15.0"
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
    palette: DominantPalette = Field(description="Aggregate palette across all sampled frames")
    avg_shot_duration_sec: float = Field(
        ...,
        gt=0.0,
        description="Mean shot duration — primary pacing signal",
    )
    cut_rhythm_class: Literal["slow", "moderate", "fast", "music-video"] = Field(
        description=("Classified cut rhythm: slow >8s, moderate 4–8s, fast 2–4s, music-video <2s")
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

    animation: Literal["word-reveal", "fade", "kinetic-bounce", "typewriter", "none"]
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


# ---------------------------------------------------------------------------
# VEAS-02: Slow-Motion Master & Speed-Ramping
# ---------------------------------------------------------------------------


class SlowMotionCandidate(BaseModel):
    """A scored video sub-segment suitable for cinematic slow-motion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: str = Field(min_length=1, description="Path to the source video file")
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    source_fps: float = Field(..., gt=0.0)
    target_fps: float = Field(default=24.0, gt=0.0)
    recommended_speed: float = Field(..., ge=0.25, le=1.0)
    slowmo_score: float = Field(..., ge=0.0, le=1.0)
    fps_headroom_score: float = Field(..., ge=0.0, le=1.0)
    motion_burst_score: float = Field(..., ge=0.0, le=1.0)
    stability_score: float = Field(..., ge=0.0, le=1.0)
    use_minterpolate: bool = Field(
        description="True when source_fps is insufficient for native HFR slow-down"
    )
    audio_mode: Literal["mute_to_music", "pitch_preserve", "ambient_dip"] = "mute_to_music"
    rationale: str = Field(description="Human-readable explanation of why segment scored high")

    @model_validator(mode="after")
    def validate_bounds(self) -> SlowMotionCandidate:
        if self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be strictly greater than start_sec ({self.start_sec})"
            )
        return self


class SpeedRampSegment(BaseModel):
    """A contiguous sub-segment of a speed-ramp transition (lead-in, core hold, or ramp-out)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    phase: Literal["ramp_in", "slowmo_hold", "ramp_out", "constant"]
    source_path: str = Field(min_length=1)
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    speed_factor: float = Field(..., ge=0.25, le=4.0)
    use_minterpolate: bool = False
    audio_mode: Literal["mute_to_music", "pitch_preserve", "ambient_dip"] = "mute_to_music"

    @property
    def source_duration_sec(self) -> float:
        """Source clip duration covered by this ramp segment."""
        return self.end_sec - self.start_sec

    @property
    def output_duration_sec(self) -> float:
        """Output timeline duration after applying speed_factor."""
        return (self.end_sec - self.start_sec) / self.speed_factor

    @model_validator(mode="after")
    def validate_bounds(self) -> SpeedRampSegment:
        if self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be strictly greater than start_sec ({self.start_sec})"
            )
        return self


class SlowMotionPlan(BaseModel):
    """Complete slow-motion detection and speed-ramp plan across one or more clips."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-02", min_length=1)
    target_fps: float = Field(default=24.0, gt=0.0)
    candidates: List[SlowMotionCandidate] = Field(default_factory=list)
    ramp_segments: List[SpeedRampSegment] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# VEAS-02: Storyline Engine & Music Structure
# ---------------------------------------------------------------------------


class ClipProfile(BaseModel):
    """Normalized visual, motion, audio, and narrative profile for a single raw video clip."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: str = Field(min_length=1)
    duration_sec: float = Field(..., gt=0.0)
    fps: float = Field(..., gt=0.0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    motion: MotionProfile
    palette: DominantPalette
    stability_score: float = Field(..., ge=0.0, le=1.0)
    has_speech: bool = False
    shot_role: Literal["establishing", "action", "detail", "atmospheric"]
    slowmo_candidates: List[SlowMotionCandidate] = Field(default_factory=list)


class MusicZone(BaseModel):
    """A structural energy zone within the music track."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    zone_type: Literal["intro", "buildup", "drop", "breakdown", "outro"]
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    mean_energy: float = Field(..., ge=0.0, le=1.0)
    peak_energy: float = Field(..., ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> MusicZone:
        if self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be strictly greater than start_sec ({self.start_sec})"
            )
        return self


class MusicStructure(BaseModel):
    """Structural and rhythmic breakdown of a music track for storyline alignment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: str = Field(min_length=1)
    duration_sec: float = Field(..., gt=0.0)
    bpm: float = Field(..., gt=0.0, le=400.0)
    beat_times: List[float] = Field(default_factory=list)
    energy_envelope: List[float] = Field(default_factory=list)
    zones: List[MusicZone] = Field(..., min_length=1)
    drop_timestamp_sec: float = Field(..., ge=0.0)
    intro_skip_sec: float = Field(default=0.0, ge=0.0)
    dip_timestamp_sec: Optional[float] = Field(default=None, ge=0.0)

    @field_validator("beat_times")
    @classmethod
    def validate_beat_times_sorted(cls, v: List[float]) -> List[float]:
        if v != sorted(v):
            raise ValueError("beat_times must be sorted in monotonically non-decreasing order")
        return v


class StoryBeat(BaseModel):
    """A single clip assignment within a 5-act narrative storyline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    act: Literal["hook", "setup", "rising_action", "climax", "resolution"]
    source_path: str = Field(min_length=1)
    in_sec: float = Field(..., ge=0.0)
    out_sec: float = Field(..., gt=0.0)
    timeline_start_sec: float = Field(..., ge=0.0)
    timeline_end_sec: float = Field(..., gt=0.0)
    speed_factor: float = Field(default=1.0, ge=0.25, le=4.0)
    use_minterpolate: bool = False
    beat_aligned: bool = True
    narrative_role: str = Field(
        description="e.g. 'visual_hook', 'establishing_wide', 'hero_slowmo'"
    )

    @model_validator(mode="after")
    def validate_timings(self) -> StoryBeat:
        if self.out_sec <= self.in_sec:
            raise ValueError("out_sec must be strictly greater than in_sec")
        if self.timeline_end_sec <= self.timeline_start_sec:
            raise ValueError("timeline_end_sec must be strictly greater than timeline_start_sec")
        return self


class StorylinePlan(BaseModel):
    """Complete 5-act narrative storyline synchronized to music structure."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-02", min_length=1)
    theme: str = "cinematic"
    music: MusicStructure
    beats: List[StoryBeat] = Field(..., min_length=1)
    total_duration_sec: float = Field(..., gt=0.0)
    act_summary: dict[str, int] = Field(
        default_factory=dict,
        description="Count of StoryBeat entries per act",
    )


# ---------------------------------------------------------------------------
# VEAS-03: Cinematic Transitions, Cinematic Effects & Smart Crop
# ---------------------------------------------------------------------------

CutEditType = Literal["hard_cut", "j_cut", "l_cut", "transition"]

TransitionBackend = Literal["ffmpeg_xfade", "ffmpeg_custom", "moderngl_glsl", "opencv_flow"]

EditorialMode = Literal["auto", "uniform"]

EditorialProfile = Literal["default", "beat_sync_reel"]

TransitionPresetName = Literal[
    "dissolve",
    "smoothleft",
    "smoothright",
    "wipeleft",
    "fadeblack",
    "circleopen",
    "zoomin",
    "radial",
    "whip_pan",
    "luma_fade",
    "flare_leak",
    "cross_zoom",
    "directional_warp",
    "glitch_displace",
    "linear_blur",
    "hblur",
    "pixelize",
    "diag_wipe",
    "strip_transition",
    "wheel_portal",
]

TransitionSfxPresetName = Literal[
    "none",
    "whoosh_soft",
    "whoosh_whip",
    "riser",
    "impact_sub",
    "flare_shimmer",
]

AcrossfadeCurve = Literal["tri", "qsin", "esin", "exp", "log", "nofade"]

EffectPresetName = Literal[
    "film_grain",
    "vignette",
    "halation_glow",
    "cinemascope",
    "chromatic_aberration",
    "ken_burns",
    "beat_flash",
    "handheld_micro",
]


class TransitionPreset(BaseModel):
    """Curated FFmpeg xfade + acrossfade transition preset definition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: TransitionPresetName
    xfade_name: str = Field(min_length=1, description="Underlying FFmpeg xfade transition name")
    default_duration_sec: float = Field(..., gt=0.0, le=5.0)
    audio_curve: AcrossfadeCurve = "tri"
    description: str = Field(min_length=1)


class TransitionSfxSpec(BaseModel):
    """Opt-in sound effect specification attached to a TransitionDirective."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preset: TransitionSfxPresetName = "whoosh_soft"
    source_path: Optional[Path] = None
    peak_offset_sec: float = Field(default=0.25, ge=0.0, le=5.0)
    gain_db: float = Field(default=-6.0, ge=-30.0, le=6.0)
    duration_sec: float = Field(default=0.50, gt=0.0, le=5.0)


class FlareSpec(BaseModel):
    """Opt-in optical light-leak / flare specification for a TransitionDirective."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["procedural", "overlay_asset"] = "procedural"
    intensity: float = Field(default=0.6, ge=0.0, le=1.0)
    warmth: float = Field(default=0.5, ge=-1.0, le=1.0)
    asset_path: Optional[Path] = None


class BoundarySignals(BaseModel):
    """Per-boundary editorial signals used by TransitionDecider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    boundary_index: int = Field(default=0, ge=0)
    act_boundary: bool = False
    scene_delta: float = Field(default=0.0, ge=0.0, le=1.0)
    beat_strength: float = Field(default=0.0, ge=0.0, le=1.0)
    motion_magnitude: float = Field(default=0.0, ge=0.0)
    left_trailing_speech: bool = False
    right_leading_speech: bool = False


class TransitionDirective(BaseModel):
    """A single planned cut or transition between two adjacent timeline segments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    from_segment_id: str = Field(min_length=1)
    to_segment_id: str = Field(min_length=1)
    edit_type: CutEditType = "transition"
    backend: TransitionBackend = "ffmpeg_xfade"
    preset: TransitionPresetName = "dissolve"
    duration_sec: float = Field(..., ge=0.0, le=5.0)
    offset_sec: float = Field(..., ge=0.0, description="FFmpeg xfade offset in seconds")
    audio_curve: AcrossfadeCurve = "tri"
    audio_lead_sec: float = Field(default=0.0, ge=0.0, le=3.0)
    audio_linger_sec: float = Field(default=0.0, ge=0.0, le=3.0)
    beat_snapped: bool = False
    decision_rationale: Optional[str] = None
    decision_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    sfx: Optional[TransitionSfxSpec] = None
    flare: Optional[FlareSpec] = None

    @model_validator(mode="after")
    def validate_edit_type_invariants(self) -> TransitionDirective:
        if self.edit_type == "hard_cut":
            if self.duration_sec != 0.0:
                raise ValueError("hard_cut directive must have duration_sec == 0.0")
            if self.audio_lead_sec != 0.0 or self.audio_linger_sec != 0.0:
                raise ValueError(
                    "hard_cut directive must have zero audio_lead_sec/audio_linger_sec"
                )
        elif self.edit_type == "transition":
            if self.duration_sec <= 0.0:
                raise ValueError("transition directive must have duration_sec > 0.0")
        elif self.edit_type == "j_cut":
            if self.audio_lead_sec <= 0.0:
                raise ValueError("j_cut directive must have audio_lead_sec > 0.0")
        elif self.edit_type == "l_cut":
            if self.audio_linger_sec <= 0.0:
                raise ValueError("l_cut directive must have audio_linger_sec > 0.0")
        return self


class TransitionPlan(BaseModel):
    """Complete opt-in transition schedule for a multi-segment timeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-03", min_length=1)
    enabled: bool = False
    editorial_mode: EditorialMode = "uniform"
    directives: List[TransitionDirective] = Field(default_factory=list)
    total_overlap_sec: float = Field(default=0.0, ge=0.0)
    effective_duration_sec: float = Field(..., ge=0.0)

    @computed_field
    @property
    def hard_cut_count(self) -> int:
        """Number of hard_cut directives in this plan."""
        return sum(1 for d in self.directives if d.edit_type == "hard_cut")

    @computed_field
    @property
    def split_edit_count(self) -> int:
        """Number of J-cut and L-cut split-edit directives in this plan."""
        return sum(1 for d in self.directives if d.edit_type in ("j_cut", "l_cut"))

    @computed_field
    @property
    def transition_count(self) -> int:
        """Number of overlapping transition directives in this plan."""
        return sum(1 for d in self.directives if d.edit_type == "transition")

    @model_validator(mode="after")
    def validate_opt_in_gate(self) -> TransitionPlan:
        if not self.enabled and self.directives:
            raise ValueError("TransitionPlan with enabled=False must have empty directives")
        if not self.enabled and self.total_overlap_sec != 0.0:
            raise ValueError("TransitionPlan with enabled=False must have total_overlap_sec=0.0")
        return self


class EffectPreset(BaseModel):
    """Curated pure-FFmpeg visual effect preset definition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: EffectPresetName
    scope: Literal["per_segment", "global"] = "global"
    default_intensity: float = Field(default=0.5, ge=0.0, le=1.0)
    description: str = Field(min_length=1)


class EffectDirective(BaseModel):
    """A single configured visual effect directive."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preset: EffectPresetName
    scope: Literal["per_segment", "global"] = "global"
    intensity: float = Field(default=0.5, ge=0.0, le=1.0)
    segment_id: Optional[str] = Field(
        default=None,
        description="Target segment_id when scope == 'per_segment'; None applies to all segments",
    )
    params: Dict[str, Union[float, str, bool]] = Field(
        default_factory=dict,
        description="Optional preset-specific overrides (e.g. aspect_ratio, zoom_end)",
    )


class EffectsPlan(BaseModel):
    """Complete opt-in visual effects stack."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-03", min_length=1)
    enabled: bool = False
    directives: List[EffectDirective] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_opt_in_gate(self) -> EffectsPlan:
        if not self.enabled and self.directives:
            raise ValueError("EffectsPlan with enabled=False must have empty directives")
        return self


class CropWindow(BaseModel):
    """Bounding box for a video crop in source pixel coordinates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class CropKeyframe(BaseModel):
    """Temporally smoothed focus-tracking crop origin at a timestamp."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    timestamp_sec: float = Field(..., ge=0.0)
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source: Literal["yolo", "face", "saliency", "center", "cropdetect"] = "saliency"


class CropAnalysisResult(BaseModel):
    """Output of conditional aspect-ratio and focus-aware crop analysis."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: str = Field(min_length=1)
    source_width: int = Field(..., gt=0)
    source_height: int = Field(..., gt=0)
    target_aspect_ratio: str = Field(min_length=1)
    crop_required: bool
    mode: Literal["identity", "static", "keyframed"]
    window: CropWindow
    keyframes: List[CropKeyframe] = Field(default_factory=list)
    mean_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    ffmpeg_filter: Optional[str] = None

    @model_validator(mode="after")
    def validate_crop_bounds(self) -> CropAnalysisResult:
        if self.window.x + self.window.width > self.source_width:
            raise ValueError("CropWindow exceeds source_width")
        if self.window.y + self.window.height > self.source_height:
            raise ValueError("CropWindow exceeds source_height")
        if self.crop_required and (self.window.width % 2 != 0 or self.window.height % 2 != 0):
            raise ValueError("Active crop dimensions must be even for yuv420p encoding")
        if not self.crop_required and self.mode != "identity":
            raise ValueError("When crop_required=False, mode must be 'identity'")
        return self


# ---------------------------------------------------------------------------
# VEAS-04: Photo Integration, Overlay Engine & Production Master
# ---------------------------------------------------------------------------

SUPPORTED_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}

PhotoMotionPresetName = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "static_clean",
]

PhotoFramingMode = Literal["blur_pillarbox", "crop_fill"]


class PhotoMotionPreset(BaseModel):
    """Curated Ken Burns / motion preset definition for still-to-video conversion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: PhotoMotionPresetName
    zoom_start: float = Field(default=1.0, ge=1.0, le=2.0)
    zoom_end: float = Field(default=1.15, ge=1.0, le=2.0)
    description: str = Field(min_length=1)


class PhotoSegmentDirective(BaseModel):
    """A single planned still-photo segment converted into a timeline video segment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_id: str = Field(min_length=1)
    source_path: str = Field(min_length=1)
    duration_sec: float = Field(..., gt=0.0, le=60.0)
    motion_preset: PhotoMotionPresetName = "zoom_in"
    framing_mode: PhotoFramingMode = "blur_pillarbox"
    target_width: int = Field(default=1920, gt=0)
    target_height: int = Field(default=1080, gt=0)
    target_fps: float = Field(default=30.0, gt=0.0)
    beat_snapped: bool = False

    @field_validator("source_path")
    @classmethod
    def validate_photo_extension(cls, v: str) -> str:
        from pathlib import Path

        ext = Path(v).suffix.lower()
        if ext not in SUPPORTED_PHOTO_EXTENSIONS:
            raise ValueError(
                f"Unsupported photo extension '{ext}' for '{v}'. "
                f"Supported: {sorted(SUPPORTED_PHOTO_EXTENSIONS)}"
            )
        return v

    @model_validator(mode="after")
    def validate_even_dimensions(self) -> PhotoSegmentDirective:
        if self.target_width % 2 != 0 or self.target_height % 2 != 0:
            raise ValueError(
                f"target_width ({self.target_width}) and target_height ({self.target_height}) "
                "must be even for yuv420p encoding"
            )
        return self


class PhotoPlan(BaseModel):
    """Complete opt-in still-photo integration plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-04", min_length=1)
    enabled: bool = False
    directives: List[PhotoSegmentDirective] = Field(default_factory=list)
    total_duration_sec: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def validate_opt_in_gate(self) -> PhotoPlan:
        if not self.enabled and self.directives:
            raise ValueError("PhotoPlan with enabled=False must have empty directives")
        if not self.enabled and self.total_duration_sec != 0.0:
            raise ValueError("PhotoPlan with enabled=False must have total_duration_sec=0.0")
        return self


OverlayType = Literal[
    "pip",
    "watermark",
    "lower_third",
    "blend_fx",
    "cutout_ride_in",
    "bw_band",
    "bw_mask",
]

OverlayPosition = Literal[
    "top_left",
    "top_right",
    "bottom_left",
    "bottom_right",
    "center",
    "custom",
]

OverlayBlendMode = Literal["screen", "overlay", "lighten", "add", "multiply"]


class FontLicenseTier(str, Enum):
    """License classification for resolved font assets."""

    OSS = "OSS"
    PERSONAL_USE_ONLY = "PERSONAL_USE_ONLY"


ScriptCode = Literal["ml", "hi", "en", "multi"]
FontClass = Literal["sans", "serif", "display", "handwritten"]


class FontCatalogEntry(BaseModel):
    """Metadata and optional local/remote location for a curated or personal-use font."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    family: str = Field(min_length=1)
    scripts: List[ScriptCode] = Field(min_length=1)
    license: str = Field(min_length=1)
    license_tier: FontLicenseTier = FontLicenseTier.OSS
    font_class: FontClass = "sans"
    filename: str = Field(min_length=1)
    download_url: Optional[str] = None
    sha256: Optional[str] = None
    local_path: Optional[Path] = None


class LutLicenseTier(str, Enum):
    """License classification for resolved 3D LUT assets."""

    OSS = "OSS"
    PERSONAL_USE_ONLY = "PERSONAL_USE_ONLY"


LutCategory = Literal["film_stock", "filmic_tone", "log_to_rec709", "mood", "personal"]


class LutCatalogEntry(BaseModel):
    """Metadata and optional local/remote location for a curated or personal-use 3D LUT."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    category: LutCategory = "film_stock"
    license: str = Field(min_length=1)
    license_tier: LutLicenseTier = LutLicenseTier.OSS
    filename: str = Field(min_length=1)
    lut_size: int = Field(default=33, ge=2, le=256)
    download_url: Optional[str] = None
    sha256: Optional[str] = None
    local_path: Optional[Path] = None
    source_repo: Optional[str] = None
    description: Optional[str] = None


class TextStyleProfile(BaseModel):
    """Visual styling parameters for complex-script RGBA PNG text rendering."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fill_hex: str = Field(default="#FFFFFF")
    gradient_end_hex: Optional[str] = Field(default=None)
    stroke_hex: Optional[str] = Field(default="#000000")
    stroke_width_px: int = Field(default=2, ge=0, le=32)
    shadow_hex: Optional[str] = Field(default="#000000")
    shadow_offset: Tuple[int, int] = Field(default=(2, 2))
    shadow_blur_px: int = Field(default=4, ge=0, le=32)
    pill_hex: Optional[str] = Field(default=None)
    pill_opacity: float = Field(default=0.75, ge=0.0, le=1.0)
    pill_radius_px: int = Field(default=12, ge=0, le=64)
    pill_padding_px: Tuple[int, int] = Field(default=(24, 12))
    font_size_px: int = Field(default=48, gt=0, le=400)
    font_class: FontClass = "sans"
    relative_position: Tuple[float, float] = Field(default=(0.5, 0.82))

    @field_validator("fill_hex")
    @classmethod
    def validate_fill_hex(cls, v: str) -> str:
        return _validate_hex_color(v)

    @field_validator("gradient_end_hex", "stroke_hex", "shadow_hex", "pill_hex")
    @classmethod
    def validate_optional_hex(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _validate_hex_color(v)

    @field_validator("relative_position")
    @classmethod
    def validate_relative_position(cls, v: Tuple[float, float]) -> Tuple[float, float]:
        x, y = v
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError(f"relative_position coordinates must be in [0.0, 1.0], got {v}")
        return v


class OverlayDirective(BaseModel):
    """A single opt-in visual overlay directive."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    overlay_id: str = Field(min_length=1)
    overlay_type: OverlayType
    source_path: Optional[str] = Field(
        default=None,
        description="Media path for pip, watermark, blend_fx, or graphic lower_third",
    )
    position: OverlayPosition = "bottom_right"
    margin_px: int = Field(default=32, ge=0)
    custom_x: Optional[int] = Field(default=None, ge=0)
    custom_y: Optional[int] = Field(default=None, ge=0)
    scale_width_ratio: float = Field(default=0.25, ge=0.05, le=1.0)
    opacity: float = Field(default=1.0, gt=0.0, le=1.0)
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: Optional[float] = Field(default=None, gt=0.0)
    blend_mode: OverlayBlendMode = "screen"
    text: Optional[str] = None
    subtitle_text: Optional[str] = None
    font_path: Optional[str] = None
    font_family: Optional[str] = None
    script: Optional[ScriptCode] = None
    style_profile: Optional[TextStyleProfile] = None
    render_as_png: bool = False
    license_warning: Optional[str] = None
    z_index: int = Field(default=0, ge=0)
    shadow_path: Optional[str] = None
    fade_in_sec: float = Field(default=0.0, ge=0.0)
    bw_contrast: float = Field(default=1.05, ge=0.0, le=3.0)
    bw_brightness: float = Field(default=0.28, ge=-1.0, le=1.0)

    @model_validator(mode="after")
    def validate_overlay_directive(self) -> OverlayDirective:
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be strictly greater than start_sec ({self.start_sec})"
            )
        if self.overlay_type in ("pip", "watermark", "blend_fx") and not self.source_path:
            raise ValueError(f"overlay_type='{self.overlay_type}' requires a non-empty source_path")
        if self.overlay_type in ("lower_third", "bw_mask") and not self.source_path and not self.text:
            raise ValueError(
                f"overlay_type='{self.overlay_type}' requires either source_path or text"
            )
        if self.position == "custom" and (self.custom_x is None or self.custom_y is None):
            raise ValueError("position='custom' requires both custom_x and custom_y")
        return self


class OverlayPlan(BaseModel):
    """Complete opt-in visual overlay compositing plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-04", min_length=1)
    enabled: bool = False
    directives: List[OverlayDirective] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_opt_in_gate(self) -> OverlayPlan:
        if not self.enabled and self.directives:
            raise ValueError("OverlayPlan with enabled=False must have empty directives")
        return self


MasteringPresetName = Literal[
    "social_1080p",
    "social_reel_punchy",
    "web_4k",
    "cinema_master",
    "prores_hq",
]


class MasteringPreset(BaseModel):
    """Broadcast/cinema-grade encoding and finishing preset specification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: MasteringPresetName
    container: Literal[".mp4", ".mov"]
    video_codec: str = Field(min_length=1)
    pixel_format: str = Field(min_length=1)
    crf: Optional[int] = Field(default=None, ge=0, le=51)
    preset_speed: Optional[str] = None
    profile_v: Optional[str] = None
    level_v: Optional[str] = None
    prores_profile: Optional[int] = Field(default=None, ge=0, le=5)
    maxrate_bps: Optional[int] = Field(default=None, gt=0)
    bufsize_bps: Optional[int] = Field(default=None, gt=0)
    target_fps: Optional[float] = Field(default=None, gt=0.0)
    audio_codec: str = Field(min_length=1)
    audio_bitrate: Optional[str] = None
    audio_sample_rate: int = Field(default=48000, gt=0)
    target_width: int = Field(..., gt=0)
    target_height: int = Field(..., gt=0)
    target_lufs: float = Field(default=-14.0, ge=-30.0, le=-5.0)
    true_peak_dbtp: float = Field(default=-1.0, ge=-6.0, le=0.0)
    lra_lu: float = Field(default=7.0, gt=0.0, le=20.0)
    sharpen_strength: float = Field(default=0.15, ge=0.0, le=1.0)
    min_bitrate_bps: int = Field(..., gt=0)
    movflags_faststart: bool = True


class ProductionAuditCheck(BaseModel):
    """Single deterministic pre-delivery quality gate check result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    check_name: str = Field(min_length=1)
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str = Field(min_length=1)


class ProductionMasterPlan(BaseModel):
    """Complete mastering configuration, FFmpeg args, and pre-delivery audit gates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-04", min_length=1)
    enabled: bool = True
    preset: MasteringPresetName = "social_1080p"
    video_filter_chain: str = Field(
        default="",
        description="Post-overlay/subtitle mastering video filter (e.g. cas/unsharp + setparams)",
    )
    audio_filter_chain: str = Field(
        default="",
        description="Unified audio mastering chain (highpass + loudnorm + alimiter)",
    )
    ffmpeg_encode_args: List[str] = Field(default_factory=list)
    audit_checks: List[ProductionAuditCheck] = Field(default_factory=list)
    passed: bool = True


# ---------------------------------------------------------------------------
# VEAS-05: Creative Trend & Style Memory
# ---------------------------------------------------------------------------


class StyleFeatureVector(BaseModel):
    """Normalized feature representation of a creative style observation or centroid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    avg_shot_duration_sec: float = Field(..., gt=0.0)
    bpm: float = Field(..., gt=0.0, le=400.0)
    spectral_centroid_mean: float = Field(..., ge=0.0)
    motion_mean: float = Field(..., ge=0.0)
    saturation_mean: float = Field(..., ge=0.0, le=1.0)
    brightness_mean: float = Field(..., ge=0.0, le=1.0)
    lab_mean_a: float
    lab_mean_b: float
    contrast_scale: float = Field(default=1.0, ge=0.0)
    cut_rhythm_class: Literal["slow", "moderate", "fast", "music-video"]
    motion_class: Literal["static", "gentle", "dynamic", "frantic"]
    mood: str

    def to_normalized_array(self) -> np.ndarray:
        """Return a 10-element float64 array normalized and clamped to [0.0, 1.0]."""
        avg_shot_duration_norm = float(
            np.clip((self.avg_shot_duration_sec - 0.25) / (20.0 - 0.25), 0.0, 1.0)
        )
        bpm_norm = float(np.clip((self.bpm - 40.0) / (220.0 - 40.0), 0.0, 1.0))
        spectral_centroid_norm = float(np.clip(self.spectral_centroid_mean / 8000.0, 0.0, 1.0))
        motion_mean_norm = float(np.clip(self.motion_mean / 25.0, 0.0, 1.0))
        saturation_norm = float(np.clip(self.saturation_mean, 0.0, 1.0))
        brightness_norm = float(np.clip(self.brightness_mean, 0.0, 1.0))
        lab_a_norm = float(np.clip((self.lab_mean_a + 128.0) / 255.0, 0.0, 1.0))
        lab_b_norm = float(np.clip((self.lab_mean_b + 128.0) / 255.0, 0.0, 1.0))
        pacing_density = float(
            np.clip((1.0 / max(self.avg_shot_duration_sec, 0.25)) / 4.0, 0.0, 1.0)
        )
        contrast_norm = float(np.clip((self.contrast_scale - 0.5) / (2.0 - 0.5), 0.0, 1.0))
        return np.array(
            [
                avg_shot_duration_norm,
                bpm_norm,
                spectral_centroid_norm,
                motion_mean_norm,
                saturation_norm,
                brightness_norm,
                lab_a_norm,
                lab_b_norm,
                pacing_density,
                contrast_norm,
            ],
            dtype=np.float64,
        )


class StyleObservation(BaseModel):
    """Single immutable style observation appended to the observations.jsonl ledger."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "1.0"
    observation_id: str
    idempotency_key: str
    timestamp: datetime
    source_type: Literal["reference", "completed_edit"]
    task_id: Optional[str] = None
    source_label: str
    features: StyleFeatureVector
    color_grade: Optional[ColorGradeProfile] = None
    subtitle_style: Optional[SubtitleStyleProfile] = None
    qc_status: Optional[Literal["PASS", "WARNING", "FAIL"]] = None
    feedback_score: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    weight: float = Field(..., ge=0.0, le=2.0)
    tags: List[str] = Field(default_factory=list)


class TrendDelta(BaseModel):
    """Temporal drift between recent observations and the overall baseline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    window_size: int = Field(..., ge=1)
    avg_shot_duration_delta_sec: float
    bpm_delta: float
    saturation_delta: float
    brightness_delta: float
    motion_delta: float
    summary: str


class StyleArchetype(BaseModel):
    """Discovered style cluster centroid with representative grade and subtitle profiles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    archetype_id: str
    label: str
    sample_count: int = Field(..., ge=1)
    centroid_features: StyleFeatureVector
    color_grade: ColorGradeProfile
    subtitle_style: SubtitleStyleProfile
    confidence: float = Field(..., ge=0.0, le=1.0)


class CreativeTrendProfile(BaseModel):
    """Aggregated style memory snapshot persisted to style_memory.json."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "1.0"
    updated_at: datetime
    total_observations: int = Field(..., ge=0)
    positive_observations: int = Field(..., ge=0)
    ema_alpha: float = Field(default=0.25, gt=0.0, le=1.0)
    global_centroid: StyleFeatureVector
    recommended_color_grade: ColorGradeProfile
    recommended_subtitle_style: SubtitleStyleProfile
    trend_delta: Optional[TrendDelta] = None
    archetypes: List[StyleArchetype] = Field(default_factory=list)
    tag_centroids: Dict[str, StyleFeatureVector] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# VEAS-06: Look 01 Beat-Sync Reel Edit Plan (edit.json)
# ---------------------------------------------------------------------------


class Look01SegmentSpec(BaseModel):
    """Single timeline segment entry persisted in a Look 01 edit.json plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_id: str = Field(min_length=1)
    source_clip: str = Field(min_length=1)
    in_point_sec: float = Field(..., ge=0.0)
    out_point_sec: float = Field(..., gt=0.0)
    speed_curve: Union[float, List[float], str] = 1.0
    transition: Optional[str] = None
    effects: List[str] = Field(default_factory=list)
    sfx_cue: Optional[str] = None
    is_bw_band: bool = False
    is_end_ramp: bool = False

    @model_validator(mode="after")
    def validate_segment_bounds(self) -> Look01SegmentSpec:
        if self.out_point_sec <= self.in_point_sec:
            raise ValueError(
                f"out_point_sec ({self.out_point_sec}) must be strictly greater than "
                f"in_point_sec ({self.in_point_sec})"
            )
        return self


class Look01EditPlan(BaseModel):
    """Pre-render timeline plan persisted to edit.json alongside _edit_vN.mp4."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    project_name: str = Field(default="look01_reel", min_length=1)
    version: int = Field(default=1, ge=1)
    editorial_profile: EditorialProfile = "beat_sync_reel"
    target_width: int = Field(default=1080, gt=0)
    target_height: int = Field(default=1920, gt=0)
    target_fps: float = Field(default=30.0, gt=0.0)
    music_path: Optional[str] = None
    music_start_sec: float = Field(default=0.0, ge=0.0)
    segments: List[Look01SegmentSpec] = Field(min_length=1)
    notes: str = ""

    @model_validator(mode="after")
    def validate_even_dimensions(self) -> Look01EditPlan:
        if self.target_width % 2 != 0 or self.target_height % 2 != 0:
            raise ValueError("target_width and target_height must be even for yuv420p encoding")
        return self


# ---------------------------------------------------------------------------
# VEAS-07: Trending Audio Discovery & Auto-Updating Trend Skills
# ---------------------------------------------------------------------------

AudioLicenseTier = Literal["cc0_pdm", "commercial_reference_only", "user_provided"]

AudioProviderName = Literal["cache", "instagrapi", "ytmusic_ytdlp", "ytdlp_url", "openverse"]


class AudioDiscoveryRequest(BaseModel):
    """Configuration for tiered trending audio discovery and local caching."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(min_length=1)
    cc0_only: bool = False
    allow_instagram_api: bool = False
    cookies_from_browser: Optional[str] = None
    cache_dir: Optional[Path] = None
    ttl_hours: float = Field(default=168.0, gt=0.0)


class AudioCandidate(BaseModel):
    """Normalized candidate track returned by a discovery provider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    track_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    artist: Optional[str] = None
    provider: AudioProviderName
    source_url: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, ge=0.0)
    license_tier: AudioLicenseTier = "commercial_reference_only"


class AudioAcquisitionResult(BaseModel):
    """Validated local audio file acquired from cache or tiered discovery providers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(min_length=1)
    provider: AudioProviderName
    track_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    artist: Optional[str] = None
    local_path: Path
    duration_sec: float = Field(..., gt=0.0)
    sample_rate_hz: Optional[int] = Field(default=None, gt=0)
    cache_hit: bool = False
    license_tier: AudioLicenseTier
    license_warning: Optional[str] = None
    source_url: Optional[str] = None


class SkillTrendUpdateResult(BaseModel):
    """Result of exporting sanitized learned trends to skill reference sidecars."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    updated: bool
    positive_observations: int = Field(..., ge=0)
    written_paths: List[Path] = Field(default_factory=list)
    skipped_reason: Optional[str] = None


# ---------------------------------------------------------------------------
# VEAS-01: Per-Clip Moody Grading, Procedural Flare Cues, & Beat-Grid Specs
# ---------------------------------------------------------------------------

LumaCategory = Literal["bright_high_luma", "balanced_mid_luma", "dark_night_indoor"]


class ClipColorMetrics(BaseModel):
    """Colorimetric luma and saturation summary sampled from a source clip."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mean_luma: float
    p5_luma: float
    p95_luma: float
    luma_spread: float
    mean_sat: float
    p95_sat: float


class MoodyGradeSpec(BaseModel):
    """Per-clip 3-tier colorimetric moody grade parameters and compiled FFmpeg filter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: LumaCategory
    brightness: float
    contrast: float
    saturation: float
    eq_filter: str
    curves_filter: str
    colorbalance_filter: str
    ffmpeg_filter: str


class AnamorphicFlareCue(BaseModel):
    """Timed procedural anamorphic flare or edge light-leak cue."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["edge_leak", "anamorphic_drop"] = "anamorphic_drop"
    start_sec: float = Field(..., ge=0.0)
    peak_sec: Optional[float] = Field(default=None, ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    intensity: float = Field(default=0.65, gt=0.0, le=1.0)
    start_x: float = Field(default=0.42, ge=0.0, le=1.0)
    end_x: float = Field(default=0.58, ge=0.0, le=1.0)
    center_y: float = Field(default=0.42, ge=0.0, le=1.0)
    warm_tint: Tuple[float, float, float] = (1.0, 0.50, 0.16)

    @model_validator(mode="after")
    def validate_flare_cue_bounds(self) -> AnamorphicFlareCue:
        if self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be strictly greater than start_sec ({self.start_sec})"
            )
        if self.peak_sec is not None and not (self.start_sec <= self.peak_sec <= self.end_sec):
            raise ValueError(
                f"peak_sec ({self.peak_sec}) must lie within [{self.start_sec}, {self.end_sec}]"
            )
        return self


class BeatGridSegmentSpec(BaseModel):
    """Frame-exact cumulative beat-grid segment specification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_index: int = Field(..., ge=0)
    timeline_start_sec: float = Field(..., ge=0.0)
    timeline_end_sec: float = Field(..., gt=0.0)
    nominal_frames: int = Field(..., gt=0)
    head_ext_frames: int = Field(default=0, ge=0)
    tail_ext_frames: int = Field(default=0, ge=0)
    actual_frames: int = Field(..., gt=0)
    kinetic_zoom: Literal["opener_pull_out", "ease_out_in", "ease_out_out"]


class BeatGridTransitionSpec(BaseModel):
    """Frame-exact transition overlap pair aligned to a cumulative beat grid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    boundary_index: int = Field(..., ge=0)
    d_frames: int = Field(..., gt=0)
    duration_sec: float = Field(..., gt=0.0)
    pair_offset_frames: int = Field(..., ge=0)
    pair_offset_sec: float = Field(..., ge=0.0)
    global_start_frame: int = Field(..., ge=0)
    pair_total_frames: int = Field(..., gt=0)
