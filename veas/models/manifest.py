"""Domain models for render manifests, asset checksums, and hardware profiles."""

from datetime import datetime, timezone
from pathlib import Path
from typing import List

from pydantic import BaseModel, ConfigDict, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SourceAssetChecksum(BaseModel):
    """SHA-256 checksum and metadata of an input asset."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file_path: Path
    sha256_hash: str
    file_size_bytes: int


class HardwareInfo(BaseModel):
    """Hardware acceleration profile used during rendering."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    encoder_used: str
    preset_used: str
    hardware_acceleration: str


class RenderManifest(BaseModel):
    """Immutable audit manifest for finished video renders.

    Provides cryptographic provenance and traceability for post-production outputs,
    recording SHA-256 hashes of all input source media, the final output master hash,
    exact FFmpeg filtergraph and CLI invocation strings, hardware profile used, and timestamps.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    output_master_path: Path
    output_sha256: str
    output_duration_sec: float
    output_file_size_bytes: int
    filtergraph_applied: str
    ffmpeg_command_executed: str
    source_assets: List[SourceAssetChecksum] = Field(default_factory=list)
    hardware: HardwareInfo
    created_at: datetime = Field(default_factory=_utcnow)
