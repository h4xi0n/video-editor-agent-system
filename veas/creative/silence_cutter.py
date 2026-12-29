"""Silence & dead-air jump-cut engine for VEAS."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Tuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from veas.models.edl import ExecutionMode, VideoSegment


class SilenceCutConfig(BaseModel):
    """Configuration for RMS-based silence detection and jump-cut range merging."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold_db: float = Field(default=-35.0, le=0.0)
    margin_s: float = Field(default=0.15, ge=0.0)
    min_silence_s: float = Field(default=0.4, ge=0.0)
    frame_ms: float = Field(default=20.0, gt=0.0)
    sample_rate: int = Field(default=16000, gt=0)


def extract_pcm_mono(source_path: Path, sample_rate: int = 16000) -> np.ndarray:
    """Decode audio stream from *source_path* to mono float32 PCM via FFmpeg."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source media not found: {source_path}")

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg PCM extraction failed for {source_path}: {stderr}")
    if not proc.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def detect_kept_ranges(
    samples: np.ndarray,
    sample_rate: int,
    duration_s: float,
    config: SilenceCutConfig,
) -> List[Tuple[float, float]]:
    """Return merged ``(start_s, end_s)`` intervals containing non-silent audio."""
    if duration_s <= 0.0 or samples.size == 0 or sample_rate <= 0:
        return []

    frame_len = max(1, int(round(sample_rate * (config.frame_ms / 1000.0))))
    num_frames = int(np.ceil(samples.size / frame_len))
    padded_len = num_frames * frame_len
    if padded_len > samples.size:
        padded = np.pad(samples.astype(np.float32, copy=False), (0, padded_len - samples.size))
    else:
        padded = samples.astype(np.float32, copy=False)

    frames = padded.reshape(num_frames, frame_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms)
    active = db >= config.threshold_db

    if not np.any(active):
        return []

    frame_dt = frame_len / float(sample_rate)
    # Bridge silent gaps shorter than min_silence_s
    min_silence_frames = int(np.ceil(config.min_silence_s / frame_dt)) if config.min_silence_s > 0 else 0
    if min_silence_frames > 1:
        bridged = active.copy()
        idx = 0
        while idx < num_frames:
            if not bridged[idx]:
                end = idx
                while end < num_frames and not bridged[end]:
                    end += 1
                if idx > 0 and end < num_frames and (end - idx) < min_silence_frames:
                    bridged[idx:end] = True
                idx = end
            else:
                idx += 1
        active = bridged

    # Convert active runs to padded, clamped (start, end) intervals
    raw_ranges: List[Tuple[float, float]] = []
    idx = 0
    while idx < num_frames:
        if active[idx]:
            end = idx
            while end < num_frames and active[end]:
                end += 1
            start_s = max(0.0, idx * frame_dt - config.margin_s)
            end_s = min(duration_s, end * frame_dt + config.margin_s)
            if end_s > start_s:
                raw_ranges.append((start_s, end_s))
            idx = end
        else:
            idx += 1

    if not raw_ranges:
        return []

    # Merge overlapping or touching intervals
    merged: List[Tuple[float, float]] = [raw_ranges[0]]
    for start_s, end_s in raw_ranges[1:]:
        prev_start, prev_end = merged[-1]
        if start_s <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end_s))
        else:
            merged.append((start_s, end_s))

    return [(round(s, 6), round(e, 6)) for s, e in merged if e > s]


def build_jumpcut_segments(
    source_path: Path,
    kept_ranges: List[Tuple[float, float]],
    *,
    execution_mode: ExecutionMode = ExecutionMode.FRAME_ACCURATE,
) -> List[VideoSegment]:
    """Convert ``kept_ranges`` into ordered ``VideoSegment`` instances."""
    segments: List[VideoSegment] = []
    for idx, (start_s, end_s) in enumerate(kept_ranges, start=1):
        if end_s <= start_s:
            continue
        segments.append(
            VideoSegment(
                segment_id=f"jumpcut_{idx:03d}",
                source_path=source_path,
                in_point_sec=float(start_s),
                out_point_sec=float(end_s),
                execution_mode=execution_mode,
            )
        )
    return segments
