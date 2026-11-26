"""Disk space headroom validation and render output size estimation."""

import shutil
from pathlib import Path


class InsufficientDiskSpaceError(Exception):
    """Raised when the target disk volume lacks sufficient headroom for rendering."""

    pass


def estimate_render_size(duration_sec: float, bitrate_kbps: int = 15000) -> int:
    """Estimate rendered video size in bytes based on duration and bitrate.

    duration_sec: duration of target render in seconds.
    bitrate_kbps: total bitrate (video + audio) in kilobits per second.
    """
    bytes_per_second = (bitrate_kbps * 1000) / 8
    return int(bytes_per_second * duration_sec)


def check_disk_headroom(target_path: Path, estimated_bytes: int, multiplier: float = 2.5) -> bool:
    """Assert available disk space meets the headroom multiplier requirement.

    Multi-stage post-production rendering requires substantial temporary disk space:
    - 1.0x allocation for the final exported master artifact.
    - 1.0x allocation for scratch working files (extracted uncompressed PCM waveforms,
      intermediate concat streams, and filtergraph scripts).
    - 0.5x minimum safety cushion to protect the host operating system against disk
      exhaustion and swap/pagefile thrashing.

    Raises InsufficientDiskSpaceError if available space < estimated_bytes * multiplier.
    Returns True if headroom is sufficient.
    """
    check_dir = target_path if target_path.is_dir() else target_path.parent
    check_dir.mkdir(parents=True, exist_ok=True)

    usage = shutil.disk_usage(check_dir)
    required_bytes = int(estimated_bytes * multiplier)

    if usage.free < required_bytes:
        raise InsufficientDiskSpaceError(
            f"Insufficient disk space on {check_dir}. "
            f"Required: {required_bytes} bytes ({required_bytes / (1024**3):.2f} GB with {multiplier}x headroom), "
            f"Available: {usage.free} bytes ({usage.free / (1024**3):.2f} GB)"
        )

    return True
