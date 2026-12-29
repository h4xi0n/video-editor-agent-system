"""Hardware encoder auto-detection, filter probing, and profile configuration."""

import platform
import re
import shutil
import subprocess
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class HardwareProfile(BaseModel):
    """Hardware encoding profile with tuned encoder presets and flags."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    encoder: str
    preset: str
    quality_flag: str
    quality_val: str
    hwaccel: Optional[str] = None
    extra_args: List[str]

    def to_ffmpeg_args(self) -> List[str]:
        """Generate command line arguments for FFmpeg video encoding."""
        args: List[str] = []
        if self.hwaccel:
            args.extend(["-hwaccel", self.hwaccel])
        args.extend(["-c:v", self.encoder])
        args.extend(self.extra_args)
        return args


def detect_hardware_encoders() -> HardwareProfile:
    """Probe system hardware and FFmpeg encoder capabilities to select optimal encoder.

    Evaluates hardware acceleration using a prioritized fallback hierarchy:
    1. NVIDIA NVENC (h264_nvenc) with CUDA acceleration and high-quality 'p6' preset
       (ideal for Windows and Linux discrete NVIDIA workstations).
    2. Apple Silicon VideoToolbox (h264_videotoolbox) with Metal/hardware acceleration
       and quality target -q:v 65 (macOS M1/M2/M3/M4 systems).
    3. Intel QuickSync Video (h264_qsv) for integrated Intel graphics.
    4. AMD Advanced Media Framework (h264_amf) with D3D11VA hardware acceleration.
    5. Universal CPU Fallback (libx264) with medium preset and visually lossless CRF 20.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    output = ""
    if ffmpeg_bin:
        try:
            res = subprocess.check_output(
                [ffmpeg_bin, "-encoders"],
                stderr=subprocess.STDOUT,
                text=True,
                timeout=5,
            )
            output = res
        except Exception:
            output = ""

    current_platform = platform.system().lower()

    # 1. NVIDIA NVENC (Windows / Linux)
    if "h264_nvenc" in output:
        return HardwareProfile(
            encoder="h264_nvenc",
            preset="p6",
            quality_flag="-cq",
            quality_val="21",
            hwaccel="cuda",
            extra_args=["-preset", "p6", "-cq", "21"],
        )

    # 2. Apple Silicon / macOS VideoToolbox
    if "h264_videotoolbox" in output or current_platform == "darwin":
        if "h264_videotoolbox" in output:
            return HardwareProfile(
                encoder="h264_videotoolbox",
                preset="default",
                quality_flag="-q:v",
                quality_val="65",
                hwaccel="videotoolbox",
                extra_args=["-q:v", "65"],
            )

    # 3. Intel QuickSync (QSV)
    if "h264_qsv" in output:
        return HardwareProfile(
            encoder="h264_qsv",
            preset="medium",
            quality_flag="-global_quality",
            quality_val="21",
            hwaccel="qsv",
            extra_args=["-global_quality", "21"],
        )

    # 4. AMD AMF
    if "h264_amf" in output:
        return HardwareProfile(
            encoder="h264_amf",
            preset="balanced",
            quality_flag="-qp_i",
            quality_val="21",
            hwaccel="d3d11va",
            extra_args=["-quality", "balanced", "-rc", "cqp"],
        )

    # 5. CPU Fallback (libx264)
    return HardwareProfile(
        encoder="libx264",
        preset="medium",
        quality_flag="-crf",
        quality_val="20",
        hwaccel=None,
        extra_args=["-crf", "20", "-preset", "medium"],
    )


def ffmpeg_has_filter(filter_name: str, *, ffmpeg_bin: Optional[str] = None) -> bool:
    """Return True if the resolved FFmpeg binary supports ``filter_name``."""
    bin_path = ffmpeg_bin or shutil.which("ffmpeg")
    if not bin_path or not filter_name:
        return False
    try:
        output = subprocess.check_output(
            [bin_path, "-hide_banner", "-filters"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        )
    except Exception:
        return False
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="replace")
    if not isinstance(output, str):
        return False
    pattern = rf"(?m)^\s*(?:[TSC\.]{{3}}\s+)?{re.escape(filter_name)}(?:\s|$)"
    return bool(re.search(pattern, output))


def build_hdr_to_sdr_filter(
    *,
    ffmpeg_bin: Optional[str] = None,
    has_zscale: Optional[bool] = None,
) -> str:
    """Build HDR-to-SDR tone-mapping filter with automatic ``zscale`` fallback.

    Uses ``zscale`` + Mobius tonemapping when ``libzimg`` is compiled into FFmpeg,
    falling back to ``colorspace=all=bt709:iall=bt2020:fast=0`` otherwise.
    """
    zscale_ok = (
        has_zscale
        if has_zscale is not None
        else ffmpeg_has_filter("zscale", ffmpeg_bin=ffmpeg_bin)
    )
    if zscale_ok:
        return (
            "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
            "tonemap=tonemap=mobius:param=0.3:desat=0.1,zscale=t=bt709:m=bt709:r=tv"
        )
    return "colorspace=all=bt709:iall=bt2020:fast=0"
