"""Domain models for the Quality Control (QC) Quartet audits and metrics."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditStatus(str, Enum):
    """Quality control verification status."""

    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"


class AuditType(str, Enum):
    """Type of Quality Control Quartet audit."""

    AV_SYNC = "avsync"
    COLOR = "color"
    LOUDNESS = "loudness"
    RENDER = "render"
    TRANSITION_AUDIO = "transition_audio"


class AVSyncMetrics(BaseModel):
    """Metrics for Audio-Video synchronization and presentation timestamp alignment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_pts_skew_ms: float
    skew_tolerance_ms: float = 20.0
    packet_discontinuities_count: int = 0


class ColorGamutMetrics(BaseModel):
    """Metrics for color gamut compliance, signal stats, and luminance clipping."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    highlight_clipping_ratio: float
    shadow_crushing_ratio: float
    clipping_tolerance_ratio: float = 0.005
    detected_color_space: str = "bt709"


class LoudnessMetrics(BaseModel):
    """Metrics for EBU R128 and ITU-R BS.1770-4 audio loudness compliance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    integrated_lufs: float
    target_lufs: float = -14.0
    lufs_tolerance: float = 0.5
    true_peak_dbtp: float
    true_peak_max_dbtp: float = -1.0
    loudness_range_lu: float


class RenderMetrics(BaseModel):
    """Metrics for container structure, faststart MOOV atom, and decode integrity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    has_moov_atom_at_start: bool
    decode_errors_count: int = 0
    duration_delta_audio_video_ms: float


class TransitionAudioQCMetrics(BaseModel):
    """Metrics for Earshot-style transition SFX synchronization, collision, and peak headroom."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    transitions_checked: int = Field(ge=0)
    max_sync_error_ms: float = Field(ge=0.0)
    sync_tolerance_ms: float = 40.0
    collisions_count: int = Field(default=0, ge=0)
    true_peak_dbtp: float
    true_peak_max_dbtp: float = -1.0


class QCAuditReport(BaseModel):
    """Formal audit report emitted by a Quality Control Quartet auditor."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    audit_type: AuditType
    status: AuditStatus
    measured_metrics: Dict[str, Any]
    threshold_metrics: Dict[str, Any]
    remediation_guidance: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)
