"""Automated slow-motion candidate detection, scoring, and speed-ramp planning."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Literal, Optional, Tuple

import numpy as np

from veas.models.creative import (
    SlowMotionCandidate,
    SlowMotionPlan,
    SpeedRampSegment,
)
from veas.models.edl import ExecutionMode, VideoSegment

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
_MESTIMATE_RE = re.compile(r"lavfi\.mestimate\.\w+=([-+]?\d*\.?\d+)")


def collect_video_paths(paths: List[Path]) -> List[Path]:
    """Expand files and directories into a sorted list of video file paths."""
    collected: List[Path] = []
    for p in paths:
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.suffix.lower() in VIDEO_EXTENSIONS:
                    collected.append(child)
        elif p.is_file() or p.suffix.lower() in VIDEO_EXTENSIONS:
            collected.append(p)
    return collected


def _parse_frame_rate(rate_str: str) -> float:
    """Parse an FFprobe fractional frame rate string like '120000/1001' or '60/1'."""
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        num = float(num_s)
        den = float(den_s)
        if den > 0:
            return num / den
        return 30.0
    val = float(rate_str)
    return val if val > 0 else 30.0


class SlowMoMaster:
    """Detects cinematic slow-motion candidates and decomposes speed-ramp timelines."""

    def __init__(self, target_fps: float = 24.0) -> None:
        self.target_fps = target_fps

    def _probe_video_metadata(self, video_path: Path) -> Tuple[float, float, int, int]:
        """Probe source FPS, duration, width, and height via ffprobe with safe fallback."""
        ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate,avg_frame_rate,duration,width,height",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return 30.0, 10.0, 1920, 1080
            payload = json.loads(proc.stdout)
            streams = payload.get("streams", [])
            fmt = payload.get("format", {})
            if not streams:
                return 30.0, 10.0, 1920, 1080
            v0 = streams[0]
            rate_str = v0.get("avg_frame_rate") or v0.get("r_frame_rate") or "30/1"
            fps = _parse_frame_rate(str(rate_str))
            dur = float(v0.get("duration") or fmt.get("duration") or 10.0)
            width = int(v0.get("width") or 1920)
            height = int(v0.get("height") or 1080)
            return max(fps, 1.0), max(dur, 0.5), max(width, 1), max(height, 1)
        except Exception:
            return 30.0, 10.0, 1920, 1080

    def _extract_motion_windows(
        self, video_path: Path, duration_sec: float
    ) -> List[Tuple[float, float, float, float, float]]:
        """Extract candidate motion windows (start, end, mean_mag, peak_mag, jitter)."""
        ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
        cmd = [
            ffmpeg_bin,
            "-v",
            "info",
            "-i",
            str(video_path),
            "-vf",
            "mestimate=method=esa,metadata=print",
            "-f",
            "null",
            "-",
        ]
        magnitudes: List[float] = []
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0:
                text = (proc.stderr or "") + "\n" + (proc.stdout or "")
                for m in _MESTIMATE_RE.finditer(text):
                    magnitudes.append(abs(float(m.group(1))))
        except Exception:
            magnitudes = []

        if len(magnitudes) >= 4:
            arr = np.asarray(magnitudes, dtype=float)
            n = len(arr)
            window_count = max(1, min(4, int(duration_sec // 3.0) or 1))
            windows: List[Tuple[float, float, float, float, float]] = []
            chunk = max(1, n // window_count)
            for idx in range(window_count):
                s_i = idx * chunk
                e_i = n if idx == window_count - 1 else min(n, (idx + 1) * chunk)
                sub = arr[s_i:e_i]
                if len(sub) == 0:
                    continue
                t_start = round((s_i / n) * duration_sec, 3)
                t_end = round((e_i / n) * duration_sec, 3)
                if t_end - t_start > 6.0:
                    mid = (t_start + t_end) / 2.0
                    t_start = round(max(0.0, mid - 2.5), 3)
                    t_end = round(min(duration_sec, mid + 2.5), 3)
                if t_end <= t_start:
                    continue
                mean_mag = float(np.mean(sub))
                peak_mag = float(np.percentile(sub, 95))
                jitter = float(np.std(np.diff(sub))) if len(sub) > 1 else 0.5
                windows.append((t_start, t_end, mean_mag, peak_mag, jitter))
            if windows:
                return windows

        # Deterministic synthetic fallback when FFmpeg mestimate yields no telemetry
        seg_len = min(4.0, max(1.5, duration_sec * 0.4))
        start_sec = round(max(0.0, (duration_sec - seg_len) * 0.5), 3)
        end_sec = round(min(duration_sec, start_sec + seg_len), 3)
        if end_sec <= start_sec:
            start_sec = 0.0
            end_sec = max(0.5, duration_sec)
        return [(start_sec, end_sec, 7.5, 18.0, 1.2)]

    @staticmethod
    def score_window(
        source_fps: float,
        start_sec: float,
        end_sec: float,
        mean_mag: float,
        peak_mag: float,
        jitter: float,
    ) -> Tuple[float, float, float, float]:
        """Compute composite slow-motion score and sub-scores in [0.0, 1.0]."""
        # 1. FPS Headroom (weight 0.30)
        if source_fps >= 119.0:
            s_fps = 1.0
        elif source_fps >= 48.0:
            s_fps = 0.8
        elif source_fps >= 24.0:
            s_fps = 0.4
        else:
            s_fps = 0.2

        # 2. Motion Magnitude & Burst Ratio (weight 0.35)
        burst_ratio = peak_mag / max(mean_mag, 0.1)
        if mean_mag > 20.0 and burst_ratio < 1.5:
            # Penalize frantic camera shake
            s_motion = 0.2
        elif mean_mag < 1.2:
            # Static shot has low slow-mo payoff
            s_motion = 0.25
        else:
            mag_score = 1.0 if 3.0 <= mean_mag <= 15.0 else max(0.3, 1.0 - abs(mean_mag - 9.0) / 20.0)
            burst_score = min(1.0, max(0.3, (burst_ratio - 1.0) / 1.5))
            s_motion = float(np.clip(0.5 * mag_score + 0.5 * burst_score, 0.0, 1.0))

        # 3. Stability / Low Jitter (weight 0.20)
        s_stability = float(np.clip(1.0 - min(jitter / 10.0, 1.0), 0.0, 1.0))

        # 4. Optimal Duration Window [1.5s, 6.0s] (weight 0.15)
        dur = max(0.0, end_sec - start_sec)
        if 1.5 <= dur <= 6.0:
            s_dur = 1.0
        elif dur < 1.5:
            s_dur = float(np.clip(dur / 1.5, 0.0, 1.0))
        else:
            s_dur = float(np.clip(1.0 - (dur - 6.0) / 8.0, 0.1, 1.0))

        composite = float(
            np.clip(0.30 * s_fps + 0.35 * s_motion + 0.20 * s_stability + 0.15 * s_dur, 0.0, 1.0)
        )
        return round(composite, 4), round(s_fps, 4), round(s_motion, 4), round(s_stability, 4)

    def analyze_clip(
        self,
        video_path: Path,
        target_fps: Optional[float] = None,
        min_confidence: float = 0.5,
        audio_mode: Literal["mute_to_music", "pitch_preserve", "ambient_dip"] = "mute_to_music",
    ) -> List[SlowMotionCandidate]:
        """Analyze a single clip and return qualifying SlowMotionCandidate segments."""
        eff_target_fps = target_fps if target_fps is not None else self.target_fps
        source_fps, duration_sec, _, _ = self._probe_video_metadata(video_path)
        windows = self._extract_motion_windows(video_path, duration_sec)

        candidates: List[SlowMotionCandidate] = []
        for start_sec, end_sec, mean_mag, peak_mag, jitter in windows:
            score, s_fps, s_motion, s_stability = self.score_window(
                source_fps=source_fps,
                start_sec=start_sec,
                end_sec=end_sec,
                mean_mag=mean_mag,
                peak_mag=peak_mag,
                jitter=jitter,
            )
            if score < min_confidence:
                continue

            if source_fps >= 100.0:
                rec_speed = 0.25
            elif source_fps >= 48.0:
                rec_speed = 0.5
            elif score >= 0.80:
                rec_speed = 0.4
            else:
                rec_speed = 0.5

            use_minterpolate = (source_fps * rec_speed) < (eff_target_fps * 0.8)
            interp_note = (
                "optical-flow minterpolate required" if use_minterpolate else "native HFR setpts"
            )
            rationale = (
                f"{source_fps:.1f}fps source at {rec_speed:.2f}x ({interp_note}); "
                f"motion_mean={mean_mag:.1f}, peak={peak_mag:.1f}, stability={s_stability:.2f}"
            )
            candidates.append(
                SlowMotionCandidate(
                    source_path=str(video_path),
                    start_sec=start_sec,
                    end_sec=end_sec,
                    source_fps=round(source_fps, 3),
                    target_fps=eff_target_fps,
                    recommended_speed=rec_speed,
                    slowmo_score=score,
                    fps_headroom_score=s_fps,
                    motion_burst_score=s_motion,
                    stability_score=s_stability,
                    use_minterpolate=use_minterpolate,
                    audio_mode=audio_mode,
                    rationale=rationale,
                )
            )

        candidates.sort(key=lambda c: c.slowmo_score, reverse=True)
        return candidates

    def build_speed_ramp(
        self,
        candidate: SlowMotionCandidate,
        ramp_in_sec: float = 0.5,
        ramp_out_sec: float = 0.5,
    ) -> List[SpeedRampSegment]:
        """Decompose a SlowMotionCandidate into 3 contiguous speed-ramp segments or 1 constant hold."""
        dur = candidate.end_sec - candidate.start_sec
        if dur > ramp_in_sec + ramp_out_sec + 0.5 and ramp_in_sec > 0.0 and ramp_out_sec > 0.0:
            t1 = round(candidate.start_sec + ramp_in_sec, 4)
            t2 = round(candidate.end_sec - ramp_out_sec, 4)
            return [
                SpeedRampSegment(
                    phase="ramp_in",
                    source_path=candidate.source_path,
                    start_sec=candidate.start_sec,
                    end_sec=t1,
                    speed_factor=0.75,
                    use_minterpolate=candidate.use_minterpolate,
                    audio_mode=candidate.audio_mode,
                ),
                SpeedRampSegment(
                    phase="slowmo_hold",
                    source_path=candidate.source_path,
                    start_sec=t1,
                    end_sec=t2,
                    speed_factor=candidate.recommended_speed,
                    use_minterpolate=candidate.use_minterpolate,
                    audio_mode=candidate.audio_mode,
                ),
                SpeedRampSegment(
                    phase="ramp_out",
                    source_path=candidate.source_path,
                    start_sec=t2,
                    end_sec=candidate.end_sec,
                    speed_factor=0.75,
                    use_minterpolate=candidate.use_minterpolate,
                    audio_mode=candidate.audio_mode,
                ),
            ]

        return [
            SpeedRampSegment(
                phase="constant",
                source_path=candidate.source_path,
                start_sec=candidate.start_sec,
                end_sec=candidate.end_sec,
                speed_factor=candidate.recommended_speed,
                use_minterpolate=candidate.use_minterpolate,
                audio_mode=candidate.audio_mode,
            )
        ]

    def build_slowmo_plan(
        self,
        video_paths: List[Path],
        task_id: str = "VEAS-02",
        target_fps: Optional[float] = None,
        min_confidence: float = 0.5,
        audio_mode: Literal["mute_to_music", "pitch_preserve", "ambient_dip"] = "mute_to_music",
    ) -> SlowMotionPlan:
        """Analyze multiple clips and assemble a complete SlowMotionPlan."""
        eff_target_fps = target_fps if target_fps is not None else self.target_fps
        all_candidates: List[SlowMotionCandidate] = []
        for path in video_paths:
            all_candidates.extend(
                self.analyze_clip(
                    path,
                    target_fps=eff_target_fps,
                    min_confidence=min_confidence,
                    audio_mode=audio_mode,
                )
            )
        all_candidates.sort(key=lambda c: c.slowmo_score, reverse=True)

        ramps: List[SpeedRampSegment] = []
        for cand in all_candidates:
            ramps.extend(self.build_speed_ramp(cand))

        return SlowMotionPlan(
            task_id=task_id,
            target_fps=eff_target_fps,
            candidates=all_candidates,
            ramp_segments=ramps,
        )

    def analyze_directory(
        self,
        input_path: Path,
        target_fps: Optional[float] = None,
        min_confidence: float = 0.5,
        task_id: str = "VEAS-02",
        audio_mode: Literal["mute_to_music", "pitch_preserve", "ambient_dip"] = "mute_to_music",
    ) -> SlowMotionPlan:
        """Scan a file or directory of clips and return a SlowMotionPlan."""
        paths = collect_video_paths([input_path])
        if not paths:
            raise ValueError(f"No video files found at {input_path}")
        return self.build_slowmo_plan(
            video_paths=paths,
            task_id=task_id,
            target_fps=target_fps,
            min_confidence=min_confidence,
            audio_mode=audio_mode,
        )

    def to_edl_segments(
        self,
        candidate: SlowMotionCandidate,
        ramp_in_sec: float = 0.5,
        ramp_out_sec: float = 0.5,
        segment_prefix: str = "slowmo",
    ) -> List[VideoSegment]:
        """Convert a SlowMotionCandidate into frame-accurate EDL VideoSegments."""
        ramps = self.build_speed_ramp(
            candidate, ramp_in_sec=ramp_in_sec, ramp_out_sec=ramp_out_sec
        )
        interp: Literal["none", "minterpolate"] = (
            "minterpolate" if candidate.use_minterpolate else "none"
        )
        edl_audio: Literal["keep", "mute", "ambient_dip"]
        if candidate.audio_mode == "mute_to_music":
            edl_audio = "mute"
        elif candidate.audio_mode == "ambient_dip":
            edl_audio = "ambient_dip"
        else:
            edl_audio = "keep"

        return [
            VideoSegment(
                segment_id=f"{segment_prefix}_{idx:02d}_{seg.phase}",
                source_path=Path(seg.source_path),
                in_point_sec=seg.start_sec,
                out_point_sec=seg.end_sec,
                speed_factor=seg.speed_factor,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
                slowmo_interpolation=interp,
                audio_mode=edl_audio,
            )
            for idx, seg in enumerate(ramps)
        ]

    @staticmethod
    def build_preview_filtergraph(candidate: SlowMotionCandidate) -> str:
        """Build a deterministic FFmpeg -vf preview filtergraph string for a candidate."""
        parts = [
            f"trim=start={candidate.start_sec:.3f}:end={candidate.end_sec:.3f}",
        ]
        if candidate.use_minterpolate:
            parts.append(
                f"minterpolate=fps={candidate.target_fps:.2f}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
            )
        pts_scale = 1.0 / candidate.recommended_speed
        parts.append(f"setpts={pts_scale:.4f}*(PTS-STARTPTS)")
        return ",".join(parts)
