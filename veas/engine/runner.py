"""Subprocess execution runner with streaming stderr progress parsing and error handling."""

import logging
import math
import re
import shutil
import subprocess
from pathlib import Path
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


def probe_frame_count(media_path: Path, ffprobe_bin: Optional[str] = None) -> int:
    """Probe the exact video frame count of a media file using ffprobe."""
    bin_path = ffprobe_bin or shutil.which("ffprobe") or "ffprobe"
    cmd = [
        bin_path,
        "-v",
        "error",
        "-count_frames",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=nb_read_frames,nb_frames",
        "-of",
        "default=nokey=1:noprint_wrappers=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise FFmpegExecutionError(
            f"ffprobe frame count failed for {media_path}: {res.stderr.strip()}",
            stderr=res.stderr,
            exit_code=res.returncode,
        )
    for line in res.stdout.splitlines():
        val = line.strip()
        if val.isdigit():
            return int(val)
    raise FFmpegExecutionError(
        f"Unable to parse frame count from ffprobe output for {media_path}: {res.stdout!r}",
        stderr=res.stderr,
        exit_code=1,
    )


def execute_chunked_encode(
    input_path: Path,
    output_path: Path,
    vf_chain: str,
    total_frames: int,
    fps: float,
    chunk_frames: int = 480,
    scratch_dir: Optional[Path] = None,
    crf: int = 15,
    preset: str = "slow",
    ffmpeg_bin: Optional[str] = None,
    ffprobe_bin: Optional[str] = None,
) -> Path:
    """Encode a long 10-bit/60p clip in 480-frame chunks, concat, mux audio, and verify frames."""
    if total_frames <= 0 or fps <= 0:
        raise ValueError(f"total_frames ({total_frames}) and fps ({fps}) must be positive")
    if chunk_frames <= 0:
        raise ValueError(f"chunk_frames ({chunk_frames}) must be positive")

    work_dir = scratch_dir or (output_path.parent / f".chunks_{output_path.stem}")
    work_dir.mkdir(parents=True, exist_ok=True)
    bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"

    num_chunks = math.ceil(total_frames / chunk_frames)
    chunk_paths: List[Path] = []
    for k in range(num_chunks):
        start_sec = (k * chunk_frames) / fps
        frames_this_chunk = min(chunk_frames, total_frames - k * chunk_frames)
        chunk_file = work_dir / f"part_{k:04d}.mp4"
        chunk_cmd = [
            "-y",
            "-ss",
            f"{start_sec:.6f}",
            "-i",
            str(input_path),
            "-frames:v",
            str(frames_this_chunk),
            "-vf",
            vf_chain,
            "-c:v",
            "libx264",
            "-crf",
            str(crf),
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-color_range",
            "tv",
            "-an",
            str(chunk_file),
        ]
        execute_ffmpeg_stream(chunk_cmd, ffmpeg_bin=bin_path)
        chunk_paths.append(chunk_file)

    concat_list = work_dir / "concat_chunks.txt"
    concat_lines = [f"file '{str(p).replace(chr(92), '/')}'" for p in chunk_paths]
    concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    concat_cmd = [
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a?",
        "-c:v",
        "copy",
        "-c:a",
        "copy",
        str(output_path),
    ]
    execute_ffmpeg_stream(concat_cmd, ffmpeg_bin=bin_path)

    out_frames = probe_frame_count(output_path, ffprobe_bin=ffprobe_bin)
    if out_frames != total_frames:
        raise FFmpegExecutionError(
            f"Chunked encode frame-count mismatch for {output_path}: "
            f"expected {total_frames}, got {out_frames}",
            exit_code=1,
        )
    return output_path
