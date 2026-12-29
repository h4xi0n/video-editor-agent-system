"""Edit Decision List (EDL) models and timeline validation invariants."""

from enum import Enum
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from veas.models.creative import (
    EffectsPlan,
    OverlayPlan,
    PhotoPlan,
    ProductionMasterPlan,
    TransitionPlan,
)


class ExecutionMode(str, Enum):
    """Rendering execution mode for video segments."""

    STREAM_COPY = "STREAM_COPY"
    FRAME_ACCURATE = "FRAME_ACCURATE"


class VideoSegment(BaseModel):
    """A bounded segment cut from a source video file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_id: str
    source_path: Path
    in_point_sec: float
    out_point_sec: float
    speed_factor: float = Field(default=1.0, ge=0.25, le=4.0)
    execution_mode: ExecutionMode = ExecutionMode.FRAME_ACCURATE
    slowmo_interpolation: Literal["none", "minterpolate"] = "none"
    audio_mode: Literal["keep", "mute", "ambient_dip"] = "keep"
    is_hdr: bool = False
    disable_autorotate: bool = False
    transpose: Optional[Literal[0, 1, 2, 3]] = None
    color_filter: Optional[str] = None
    kinetic_zoom: Optional[Literal["none", "opener_pull_out", "ease_out_in", "ease_out_out"]] = None
    target_frames: Optional[int] = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_segment_boundaries(self) -> "VideoSegment":
        if self.out_point_sec <= self.in_point_sec:
            raise ValueError(
                f"Segment out_point ({self.out_point_sec}s) must be strictly greater than "
                f"in_point ({self.in_point_sec}s)"
            )
        return self


class AudioBed(BaseModel):
    """Background audio track with dynamic sidechain ducking settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_path: Path
    base_volume_db: float = Field(default=-18.0)
    ducking_enabled: bool = Field(default=True)
    ducking_attenuation_db: float = Field(default=-14.0)
    ducking_attack_ms: int = Field(default=50)
    ducking_release_ms: int = Field(default=350)


class ColorGradeSpec(BaseModel):
    """Color grading specifications including 3D LUTs and parametric adjustments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lut_path: Optional[Path] = None
    contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    brightness: float = Field(default=0.0, ge=-1.0, le=1.0)
    saturation: float = Field(default=1.0, ge=0.0, le=3.0)
    target_color_space: str = "bt709"
    lut_intensity: float = Field(default=1.0, ge=0.0, le=1.0)
    lut_interp: Literal["tetrahedral", "trilinear", "pyramid", "prism", "nearest"] = "tetrahedral"
    lut_bit_depth: Literal["default", "rgb48le"] = "default"
    input_color_range: Optional[Literal["tv", "pc"]] = None
    input_color_matrix: Optional[str] = None
    vignette_angle: Optional[str] = None
    grain_c0s: Optional[int] = Field(default=None, ge=0, le=100)
    source_log_profile: Optional[str] = None

    @property
    def uses_look01_chain(self) -> bool:
        """True when Look 01 precision 16-bit LUT chain options are active."""
        return bool(
            self.lut_bit_depth == "rgb48le"
            or self.input_color_range is not None
            or self.input_color_matrix is not None
            or self.vignette_angle is not None
            or self.grain_c0s is not None
        )


class SubtitleSpec(BaseModel):
    """Subtitle burn-in styling and transcript specifications."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    transcript_path: Path
    burn_in: bool = Field(default=True)
    font_name: str = "Arial Black"
    font_size: int = Field(default=24)
    primary_color_hex: str = Field(default="&H0000FFFF")
    outline_color_hex: str = Field(default="&H00000000")
    outline_width: int = Field(default=2)
    alignment: int = Field(default=2)
    fonts_dir: Optional[Path] = None


class DraftProfile(BaseModel):
    """Proxy / draft render settings for fast low-resolution previews."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = False
    max_height: int = Field(default=720, gt=0)
    preset: str = "ultrafast"
    crf: int = Field(default=28, ge=0, le=51)
    max_fps: Optional[float] = Field(default=30.0, gt=0.0)


class TimelineEDL(BaseModel):
    """Complete Edit Decision List representing the full post-production assembly.

    Invariants:
        1. Must contain at least one VideoSegment.
        2. Stream Copy vs Filtering Mutual Exclusion:
           If any aesthetic filter is configured (color grading, sidechain audio ducking,
           or burned-in subtitles), no segment may use ExecutionMode.STREAM_COPY.
           Stream copy passes raw compressed bitstream packets directly to the muxer,
           preventing any pixel or sample transformations. Such timelines require
           FRAME_ACCURATE re-encoding.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    target_width: int = 1920
    target_height: int = 1080
    target_fps: float = 60.0
    audio_sample_rate: int = 48000
    segments: List[VideoSegment] = Field(default_factory=list)
    audio_bed: Optional[AudioBed] = None
    color_grade: Optional[ColorGradeSpec] = None
    subtitles: Optional[SubtitleSpec] = None
    transition_plan: Optional[TransitionPlan] = None
    effects_plan: Optional[EffectsPlan] = None
    crop_filter: Optional[str] = None
    photo_plan: Optional[PhotoPlan] = None
    overlay_plan: Optional[OverlayPlan] = None
    production_master_plan: Optional[ProductionMasterPlan] = None
    premixed_audio_path: Optional[Path] = None
    draft_profile: Optional[DraftProfile] = None

    @model_validator(mode="after")
    def validate_timeline_invariants(self) -> "TimelineEDL":
        if not self.segments:
            raise ValueError("TimelineEDL must contain at least one VideoSegment")

        # Hard-cut-only plans stay STREAM_COPY-eligible; split-edits and transitions need re-encoding
        has_transitions = bool(
            self.transition_plan
            and self.transition_plan.enabled
            and self.transition_plan.directives
            and any(d.edit_type != "hard_cut" for d in self.transition_plan.directives)
        )
        has_visual_effects = bool(
            self.effects_plan and self.effects_plan.enabled and self.effects_plan.directives
        )
        has_photos = bool(
            self.photo_plan and self.photo_plan.enabled and self.photo_plan.directives
        )
        has_overlays = bool(
            self.overlay_plan and self.overlay_plan.enabled and self.overlay_plan.directives
        )
        has_master = bool(self.production_master_plan and self.production_master_plan.enabled)
        has_effects = bool(
            self.color_grade
            or (self.audio_bed and self.audio_bed.ducking_enabled)
            or (self.subtitles and self.subtitles.burn_in)
            or has_transitions
            or has_visual_effects
            or self.crop_filter
            or has_photos
            or has_overlays
            or has_master
        )
        if has_effects:
            for seg in self.segments:
                if seg.execution_mode == ExecutionMode.STREAM_COPY:
                    raise ValueError(
                        f"Segment {seg.segment_id} specifies STREAM_COPY, but active "
                        f"aesthetic filters (color grade, ducking, subtitles, transitions, "
                        f"effects, crop, photos, overlays, or mastering) require "
                        f"FRAME_ACCURATE re-encoding."
                    )

        for seg in self.segments:
            if seg.execution_mode == ExecutionMode.STREAM_COPY and (
                seg.speed_factor != 1.0
                or seg.slowmo_interpolation != "none"
                or seg.audio_mode != "keep"
                or seg.is_hdr
                or seg.color_filter is not None
                or seg.transpose is not None
                or seg.kinetic_zoom not in (None, "none")
            ):
                raise ValueError(
                    f"Segment {seg.segment_id} specifies STREAM_COPY, but speed_factor, "
                    f"minterpolate, audio_mode, HDR, transpose, color_filter, or kinetic_zoom "
                    f"requires FRAME_ACCURATE re-encoding."
                )
        return self

    def to_fcpxml(
        self,
        output_path: Optional[Path] = None,
        *,
        project_name: Optional[str] = None,
    ) -> str:
        """Export this TimelineEDL to an FCPXML v1.10 string."""
        from veas.engine.fcpxml import export_fcpxml

        return export_fcpxml(self, output_path=output_path, project_name=project_name)
