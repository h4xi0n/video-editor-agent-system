"""Domain models for media container and stream probing."""

from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class VideoStreamInfo(BaseModel):
    """Metadata describing a single video stream within a container."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int
    codec_name: str
    codec_long_name: str
    profile: Optional[str] = None
    width: int
    height: int
    aspect_ratio: str
    pixel_format: str
    frame_rate: str
    duration_sec: float
    bit_rate: Optional[int] = None
    color_space: Optional[str] = "bt709"
    color_transfer: Optional[str] = "bt709"
    color_primaries: Optional[str] = "bt709"


class AudioStreamInfo(BaseModel):
    """Metadata describing a single audio stream within a container."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int
    codec_name: str
    codec_long_name: str
    sample_rate: int
    channels: int
    channel_layout: str
    duration_sec: float
    bit_rate: Optional[int] = None


class MediaProbeManifest(BaseModel):
    """Immutable probe manifest describing container and stream characteristics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file_path: Path
    file_size_bytes: int
    container_format: str
    duration_sec: float
    overall_bit_rate: int
    video_streams: List[VideoStreamInfo] = Field(default_factory=list)
    audio_streams: List[AudioStreamInfo] = Field(default_factory=list)
    probed_at: datetime = Field(default_factory=_utcnow)
