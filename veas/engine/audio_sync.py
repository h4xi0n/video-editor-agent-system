"""Acoustic synchronization engine using FFT cross-correlation and sample drift detection."""

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from scipy import signal

logger = logging.getLogger(__name__)


def extract_mono_waveform(
    media_path: Path,
    sample_rate: int = 16000,
    duration_sec: Optional[float] = None,
) -> np.ndarray:
    """Extract raw 16-bit PCM mono audio stream directly into a normalized float32 NumPy array."""
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
    ]
    if duration_sec is not None:
        cmd.extend(["-t", str(duration_sec)])
    cmd.extend(
        [
            "-i",
            str(media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-f",
            "s16le",
            "pipe:1",
        ]
    )

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    raw_bytes, stderr = proc.communicate()

    if proc.returncode != 0 and not raw_bytes:
        logger.warning("FFmpeg extraction returned code %d: %s", proc.returncode, stderr.decode())
        return np.array([], dtype=np.float32)

    if not raw_bytes:
        return np.array([], dtype=np.float32)

    pcm_int16 = np.frombuffer(raw_bytes, dtype=np.int16)
    return pcm_int16.astype(np.float32) / 32768.0


def compute_audio_offset(
    ref_waveform: np.ndarray,
    target_waveform: np.ndarray,
    sample_rate: int = 16000,
) -> Tuple[float, float]:
    """Compute time delay offset Delta t between reference and target waveforms using FFT cross-correlation.

    Mathematical Formulation:
        Continuous cross-correlation between reference f(t) and target g(t) is defined as:
            (f * g)(tau) = integral f(t) * g(t - tau) dt
        By the Convolution Theorem:
            F{f * g} = F{f} * F{g}*
        which is computed in O(N log N) time via FFT convolution:
            corr = fftconvolve(ref, target[::-1], mode="full")

    Peak-to-Lag Offset Derivation:
        For discrete arrays of lengths N_ref and N_target, the full convolution output
        has length (N_ref + N_target - 1). Time-reversing the target waveform maps
        a time lag of Delta t (where target[t] ~= ref[t - Delta t]) such that the maximum
        correlation peak occurs at index:
            peak_idx = (N_target - 1) - lag_samples
        Rearranging yields the exact sample lag:
            lag_samples = (N_target - 1) - peak_idx
            offset_seconds = lag_samples / sample_rate

        Sign Convention:
            offset_seconds > 0: target audio starts later than reference audio (lagging).
            offset_seconds < 0: target audio starts earlier than reference audio (leading).

    Confidence Metric:
        Confidence is evaluated as the ratio of peak correlation magnitude to the median
        noise floor across the full correlation spectrum:
            confidence = max(|corr|) / max(median(|corr|), 1e-9)
        A confidence threshold of 4.5 separates distinct acoustic events from ambient noise
        or uncorrelated audio streams.

    Returns:
        (offset_seconds, confidence)
    """
    if len(ref_waveform) == 0 or len(target_waveform) == 0:
        return 0.0, 0.0

    # Cross-correlation via FFT convolution
    corr = signal.fftconvolve(ref_waveform, target_waveform[::-1], mode="full")
    abs_corr = np.abs(corr)
    peak_idx = int(np.argmax(abs_corr))

    n_target = len(target_waveform)
    # Target delayed by Delta t -> peak_idx = (n_target - 1) - lag
    lag_samples = (n_target - 1) - peak_idx
    offset_seconds = lag_samples / float(sample_rate)

    median_val = float(np.median(abs_corr))
    max_val = float(abs_corr[peak_idx])
    confidence = max_val / max(median_val, 1e-9)

    if confidence < 4.5:
        logger.warning(
            "Low audio cross-correlation confidence: %.2f (< 4.5). "
            "Waveforms may be uncorrelated, silent, or noisy.",
            confidence,
        )

    return offset_seconds, confidence


def detect_sample_drift(
    ref_full: np.ndarray,
    target_full: np.ndarray,
    sample_rate: int = 16000,
    window_sec: float = 30.0,
) -> float:
    """Detect sample clock drift between two audio recordings using dual-window cross-correlation.

    Ungenlocked independent recording hardware (e.g. DSLR camera mic vs dedicated field recorder)
    often suffer from subtle quartz crystal oscillator clock drift (e.g. 48002 Hz vs 47998 Hz).
    Over long takes (30+ minutes), this causes noticeable lip-sync desynchronization.

    Algorithm:
        1. Window 1 (Head): Computes alignment offset_start over the first window_sec seconds.
        2. Window 2 (Tail): Computes alignment offset_end over the final window_sec seconds.
        3. Drift Rate Calculation:
            drift_rate = (offset_end - offset_start) / elapsed_time (sec drift per sec elapsed).

    Downstream Remediation:
        If drift_rate != 0, an FFmpeg `aresample=async=1` or `asetrate` filter is inserted
        to stretch or compress audio samples to maintain continuous lip-sync lock.

    Returns:
        The estimated clock drift rate (seconds of drift per second elapsed).
    """
    win_len = int(window_sec * sample_rate)
    min_len = min(len(ref_full), len(target_full))
    if min_len < 2 * win_len:
        # File too short for dual window, fall back to single window
        return 0.0

    # Window 1: Start
    ref_start = ref_full[:win_len]
    tgt_start = target_full[:win_len]
    offset_start, _ = compute_audio_offset(ref_start, tgt_start, sample_rate)

    # Window 2: End
    ref_end = ref_full[min_len - win_len : min_len]
    tgt_end = target_full[min_len - win_len : min_len]
    offset_end, _ = compute_audio_offset(ref_end, tgt_end, sample_rate)

    elapsed_time = (min_len - win_len) / float(sample_rate)
    if elapsed_time <= 0:
        return 0.0

    drift_rate = (offset_end - offset_start) / elapsed_time
    return drift_rate
