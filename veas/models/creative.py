"""Pydantic v2 domain models for creative intelligence analysis artifacts."""

from __future__ import annotations

import re
from typing import Dict, List, Literal, Optional, Tuple, Union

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


class TransitionDirective(BaseModel):
    """A single planned transition between two adjacent timeline segments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    from_segment_id: str = Field(min_length=1)
    to_segment_id: str = Field(min_length=1)
    preset: TransitionPresetName = "dissolve"
    duration_sec: float = Field(..., gt=0.0, le=5.0)
    offset_sec: float = Field(..., ge=0.0, description="FFmpeg xfade offset in seconds")
    audio_curve: AcrossfadeCurve = "tri"
    beat_snapped: bool = False


class TransitionPlan(BaseModel):
    """Complete opt-in transition schedule for a multi-segment timeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default="VEAS-03", min_length=1)
    enabled: bool = False
    directives: List[TransitionDirective] = Field(default_factory=list)
    total_overlap_sec: float = Field(default=0.0, ge=0.0)
    effective_duration_sec: float = Field(..., ge=0.0)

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
    source: Literal["face", "saliency", "center", "cropdetect"] = "saliency"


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
