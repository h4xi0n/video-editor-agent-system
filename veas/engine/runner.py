"""Subprocess execution runner with streaming stderr progress parsing and error handling."""

import logging
import re
import shutil
import subprocess
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class FFmpegExecutionError(Exception):
    """Raised when an FFmpeg process exits with a non-zero exit code."""

    def __init__(self, message: str, stderr: str = "", exit_code: int = 1):
        super().__init__(message)
        self.stderr = stderr
        self.exit_code = exit_code


PROGRESS_REGEX = re.compile(
    r"(?:frame=\s*(?P<frame>\d+))?\s*"
    r"(?:fps=\s*(?P<fps>[\d\.]+))?\s*"
    r"(?:q=\s*(?P<q>[\d\.\-]+))?\s*"
    r"(?:size=\s*(?P<size>\d+\w+))?\s*"
    r"(?:time=\s*(?P<time>[\d\:\.]+))?\s*"
    r"(?:bitrate=\s*(?P<bitrate>[\d\.]+kbits/s))?\s*"
    r"(?:speed=\s*(?P<speed>[\d\.]+x))?"
)


def parse_progress_line(line: str) -> Optional[Dict[str, str]]:
    """Parse key-value metrics from an FFmpeg stderr progress update."""
    match = PROGRESS_REGEX.search(line)
    if not match:
        return None

    metrics = {k: v for k, v in match.groupdict().items() if v is not None}
    return metrics if metrics else None


def execute_ffmpeg_stream(
    cmd_args: List[str],
    progress_callback: Optional[Callable[[Dict[str, str]], None]] = None,
    ffmpeg_bin: Optional[str] = None,
) -> int:
    """Execute an FFmpeg process with streaming stderr progress monitoring.

    FFmpeg outputs encode progress (frame count, fps, bitrate, render time) to stderr
    using carriage returns (\\r) or newlines. This runner streams stderr lines in real time,
    parses telemetry regex metrics, invokes progress_callback if provided, and captures
    a tail buffer for diagnostic error reporting in case of non-zero termination.

    Args:
        cmd_args: List of argument strings passed to FFmpeg.
        progress_callback: Optional callback invoked with parsed progress metrics.
        ffmpeg_bin: Path to FFmpeg executable (auto-discovered if None).

    Returns:
        Process exit code (0 on success).

    Raises:
        FFmpegExecutionError: If FFmpeg exits with a non-zero code.
    """
    bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
    full_cmd = [bin_path] + cmd_args

    proc = subprocess.Popen(
        full_cmd,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
        universal_newlines=True,
    )

    stderr_buffer: List[str] = []

    if proc.stderr:
        for raw_line in proc.stderr:
            line = raw_line.strip()
            stderr_buffer.append(line)
            metrics = parse_progress_line(line)
            if metrics and progress_callback:
                progress_callback(metrics)

    proc.wait()

    if proc.returncode != 0:
        tail = "\n".join(stderr_buffer[-20:]) if stderr_buffer else "No stderr captured"
        raise FFmpegExecutionError(
            f"FFmpeg process terminated with exit code {proc.returncode}:\n{tail}",
            stderr="\n".join(stderr_buffer),
            exit_code=proc.returncode,
        )

    return 0
