"""Procedural lavfi transition SFX synthesis, offline float32 PCM mixing, and alignment."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

from veas.engine.qc.loudness import parse_ebur128_loudness
from veas.models.creative import TransitionDirective, TransitionSfxSpec


def decode_pcm_f32(
    input_args: Sequence[str],
    *,
    sample_rate: int = 48000,
    ffmpeg_bin: Optional[str] = None,
) -> np.ndarray:
    """Decode an audio input or lavfi source to float32 stereo PCM via FFmpeg."""
    bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        bin_path,
        "-v",
        "error",
        *input_args,
        "-ac",
        "2",
        "-ar",
        str(int(sample_rate)),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    raw = subprocess.check_output(cmd)
    if not raw:
        return np.zeros((0, 2), dtype=np.float32)
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def measure_pcm_ebur128(
    pcm: np.ndarray,
    *,
    sample_rate: int = 48000,
    ffmpeg_bin: Optional[str] = None,
) -> Tuple[float, float, float]:
    """Measure (integrated_lufs, true_peak_dbtp, lra_lu) of float32 stereo PCM via ebur128."""
    bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        bin_path,
        "-v",
        "info",
        "-f",
        "f32le",
        "-ar",
        str(int(sample_rate)),
        "-ac",
        "2",
        "-i",
        "pipe:0",
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(
        cmd,
        input=np.ascontiguousarray(pcm, dtype=np.float32).tobytes(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=True,
    )
    out_text = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
    summary_text = out_text.split("Summary:")[-1] if "Summary:" in out_text else out_text
    return parse_ebur128_loudness(summary_text)


def soft_limit_pcm(pcm: np.ndarray, *, limit_dbfs: float = -1.0) -> np.ndarray:
    """Smoothly soft-limit float32 samples strictly below ``limit_dbfs``."""
    limit = float(10.0 ** (limit_dbfs / 20.0))
    if pcm.size == 0:
        return pcm.astype(np.float32, copy=True)
    knee = 0.85 * limit
    abs_x = np.abs(pcm)
    if float(abs_x.max()) <= limit * 0.9999:
        return pcm.astype(np.float32, copy=False)
    over = abs_x > knee
    headroom = limit - knee
    compressed = knee + headroom * np.tanh((abs_x[over] - knee) / max(headroom, 1e-6))
    out = pcm.astype(np.float32, copy=True)
    out[over] = np.sign(pcm[over]) * compressed
    return np.clip(out, -limit * 0.9999, limit * 0.9999).astype(np.float32)


class SfxEngine:
    """Offline FFmpeg lavfi transition SFX synthesizer and alignment filter builder."""

    def build_lavfi_input_args(
        self,
        sfx: TransitionSfxSpec,
        *,
        sample_rate: int = 48000,
    ) -> List[str]:
        """Build offline FFmpeg `-f lavfi -i <expr>` input arguments for a procedural SFX preset."""
        if sfx.preset == "none":
            raise ValueError("Cannot build lavfi input args for sfx preset 'none'")

        dur = max(0.05, float(sfx.duration_sec))
        sr = int(sample_rate)

        if sfx.preset == "whoosh_soft":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=pink:r={sr},"
                f"bandpass=f=600:w=400,"
                f"volume='sin(PI*t/{dur:.3f})':eval=frame"
            )
        elif sfx.preset == "whoosh_whip":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=white:r={sr},"
                f"bandpass=f=1400:w=800,"
                f"volume='pow(sin(PI*t/{dur:.3f}),1.5)':eval=frame"
            )
        elif sfx.preset == "riser":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=pink:r={sr},"
                f"highpass=f=180,lowpass=f=3600,"
                f"volume='pow(t/{dur:.3f},2)':eval=frame"
            )
        elif sfx.preset == "impact_sub":
            expr = (
                f"aevalsrc='sin(2*PI*(90-55*min(t/{dur:.3f},1))*t)*exp(-6*t)'"
                f":d={dur:.3f}:s={sr}"
            )
        elif sfx.preset == "flare_shimmer":
            expr = (
                f"aevalsrc='0.5*sin(2*PI*880*t)+0.35*sin(2*PI*1320*t)+0.15*sin(2*PI*1760*t)'"
                f":d={dur:.3f}:s={sr},"
                f"lowpass=f=2400,"
                f"volume='sin(PI*t/{dur:.3f})':eval=frame"
            )
        else:
            raise ValueError(f"Unsupported transition SFX preset: '{sfx.preset}'")

        return ["-f", "lavfi", "-i", expr]

    def compute_alignment(
        self,
        directive: TransitionDirective,
        sfx: TransitionSfxSpec,
    ) -> Tuple[float, int]:
        """Compute (trim_start_sec, delay_ms) to align SFX peak to the transition midpoint.

        When `anchor_sec = midpoint - peak_offset_sec` is negative (near t=0),
        `delay_ms` is clamped to 0 and the head of the SFX is trimmed via `atrim=start=...`
        so the peak still lands at the exact transition midpoint.
        """
        midpoint_sec = directive.offset_sec + (directive.duration_sec * 0.5)
        anchor_sec = midpoint_sec - sfx.peak_offset_sec
        if anchor_sec < 0.0:
            return round(abs(anchor_sec), 4), 0
        return 0.0, int(round(anchor_sec * 1000.0))

    def build_sfx_filter_chain(
        self,
        directive: TransitionDirective,
        input_idx: int,
        out_label: str,
        *,
        sample_rate: int = 48000,
    ) -> str:
        """Build the per-transition audio normalization, gain, alignment, and padding chain."""
        sfx = directive.sfx
        if sfx is None or sfx.preset == "none":
            raise ValueError("TransitionDirective must have an active TransitionSfxSpec")

        trim_start_sec, delay_ms = self.compute_alignment(directive, sfx)
        stages: List[str] = []

        if trim_start_sec > 0.0:
            stages.append(
                f"atrim=start={trim_start_sec:.4f}:duration={sfx.duration_sec:.3f},asetpts=PTS-STARTPTS"
            )
        elif sfx.source_path is not None:
            stages.append(f"atrim=start=0:duration={sfx.duration_sec:.3f},asetpts=PTS-STARTPTS")

        stages.append(f"aformat=sample_rates={int(sample_rate)}:channel_layouts=stereo")
        stages.append(f"volume={sfx.gain_db:.1f}dB")
        stages.append(f"adelay={delay_ms}|{delay_ms}")
        stages.append("apad")

        return f"[{input_idx}:a]{','.join(stages)}[{out_label}]"

    def mix_sfx_offline(
        self,
        base_audio_path: Path,
        sfx_directives: Sequence[TransitionDirective],
        out_wav_path: Path,
        *,
        total_duration_sec: float,
        sample_rate: int = 48000,
        target_lufs: float = -14.0,
        true_peak_limit_dbfs: float = -1.0,
        ffmpeg_bin: Optional[str] = None,
    ) -> Path:
        """Mix base audio and sample-accurate SFX streams offline in float32 stereo PCM."""
        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        sr = int(sample_rate)
        target_samples = max(1, int(round(total_duration_sec * sr)))

        music = decode_pcm_f32(["-i", str(base_audio_path)], sample_rate=sr, ffmpeg_bin=ffmpeg_bin)
        mix = np.zeros((target_samples, 2), dtype=np.float32)

        if len(music) > 0:
            if len(music) < target_samples:
                fade_samples = min(int(round(0.010 * sr)), len(music))
                if fade_samples > 0:
                    fade = (
                        0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fade_samples, dtype=np.float32)))
                    )[:, None]
                    music = music.copy()
                    music[-fade_samples:] *= fade
                mix[: len(music)] = music
            else:
                mix[:] = music[:target_samples]
                fade_samples = min(int(round(0.010 * sr)), target_samples)
                if fade_samples > 0:
                    fade = (
                        0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fade_samples, dtype=np.float32)))
                    )[:, None]
                    mix[-fade_samples:] *= fade

        for directive in sfx_directives:
            if directive.edit_type != "transition":
                continue
            sfx = directive.sfx
            if sfx is None or sfx.preset == "none":
                continue
            input_args = (
                ["-i", str(sfx.source_path)]
                if sfx.source_path is not None
                else self.build_lavfi_input_args(sfx, sample_rate=sr)
            )
            sfx_pcm = decode_pcm_f32(input_args, sample_rate=sr, ffmpeg_bin=ffmpeg_bin)
            if len(sfx_pcm) == 0:
                continue

            midpoint_sec = float(directive.offset_sec) + float(directive.duration_sec) * 0.5
            anchor_sec = midpoint_sec - float(sfx.peak_offset_sec)
            if anchor_sec < 0.0:
                trim_samples = int(round(abs(anchor_sec) * sr))
                sfx_pcm = sfx_pcm[trim_samples:]
                start_sample = 0
            else:
                start_sample = int(round(anchor_sec * sr))

            if start_sample >= target_samples or len(sfx_pcm) == 0:
                continue

            gain = float(10.0 ** (float(sfx.gain_db) / 20.0))
            end_sample = min(target_samples, start_sample + len(sfx_pcm))
            n_copy = end_sample - start_sample
            mix[start_sample:end_sample] += sfx_pcm[:n_copy] * gain

        measured_lufs, _, _ = measure_pcm_ebur128(mix, sample_rate=sr, ffmpeg_bin=ffmpeg_bin)
        mix *= float(10.0 ** ((target_lufs - measured_lufs) / 20.0))
        mix = soft_limit_pcm(mix, limit_dbfs=true_peak_limit_dbfs)

        post_lufs, _, _ = measure_pcm_ebur128(mix, sample_rate=sr, ffmpeg_bin=ffmpeg_bin)
        if abs(post_lufs - target_lufs) > 0.05:
            mix *= float(10.0 ** ((target_lufs - post_lufs) / 20.0))
            mix = soft_limit_pcm(mix, limit_dbfs=true_peak_limit_dbfs)

        bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
        tmp_wav = out_wav_path.with_name(f".{out_wav_path.stem}.tmp.wav")
        cmd_wav = [
            bin_path,
            "-y",
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(sr),
            "-ac",
            "2",
            "-i",
            "pipe:0",
            "-c:a",
            "pcm_f32le",
            str(tmp_wav),
        ]
        subprocess.run(
            cmd_wav,
            input=np.ascontiguousarray(mix, dtype=np.float32).tobytes(),
            check=True,
        )
        if tmp_wav.exists():
            tmp_wav.replace(out_wav_path)
        return out_wav_path
