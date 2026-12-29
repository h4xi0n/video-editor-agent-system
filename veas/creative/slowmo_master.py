"""Automated slow-motion candidate detection, scoring, and speed-ramp planning."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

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

    def probe_extended_metadata(self, video_path: Path) -> Dict[str, Any]:
        """Probe extended stream metadata including color_range, color_transfer, rotation, and 30p-in-60p."""
        ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate,avg_frame_rate,duration,width,height,color_range,color_transfer:stream_tags=rotate:stream_side_data=rotation",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ]
        defaults: Dict[str, Any] = {
            "fps": 30.0,
            "duration_sec": 10.0,
            "width": 1920,
            "height": 1080,
            "color_range": None,
            "color_transfer": None,
            "rotation": 0,
            "is_30p_in_60p": False,
        }
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
            if proc.returncode != 0 or not proc.stdout.strip():
                return defaults
            payload = json.loads(proc.stdout)
            streams = payload.get("streams", [])
            fmt = payload.get("format", {})
            if not streams:
                return defaults
            v0 = streams[0]
            rate_str = v0.get("avg_frame_rate") or v0.get("r_frame_rate") or "30/1"
            fps = max(_parse_frame_rate(str(rate_str)), 1.0)
            dur = max(float(v0.get("duration") or fmt.get("duration") or 10.0), 0.5)
            width = max(int(v0.get("width") or 1920), 1)
            height = max(int(v0.get("height") or 1080), 1)
            rotation = 0
            tags = v0.get("tags") or {}
            if "rotate" in tags:
                rotation = int(float(tags["rotate"]))
            else:
                for sd in v0.get("side_data_list") or []:
                    if "rotation" in sd:
                        rotation = int(float(sd["rotation"]))
                        break
            is_30p_in_60p = self.detect_30p_in_60p(video_path, fps=fps) if fps >= 48.0 else False
            return {
                "fps": fps,
                "duration_sec": dur,
                "width": width,
                "height": height,
                "color_range": v0.get("color_range"),
                "color_transfer": v0.get("color_transfer"),
                "rotation": rotation,
                "is_30p_in_60p": is_30p_in_60p,
            }
        except Exception:
            return defaults

    def detect_30p_in_60p(
        self,
        video_path: Path,
        frame_diffs: Optional[Sequence[float]] = None,
        fps: Optional[float] = None,
    ) -> bool:
        """Detect 30p content doubled into a 60p container (every frame appears twice)."""
        eff_fps = fps
        if eff_fps is None:
            eff_fps, _, _, _ = self._probe_video_metadata(video_path)
        if eff_fps < 48.0:
            return False

        if frame_diffs is not None:
            diffs = [abs(float(d)) for d in frame_diffs]
            if len(diffs) < 4:
                return False
            even_diffs = diffs[0::2]
            odd_diffs = diffs[1::2]
            dup_even = sum(1 for d in even_diffs if d <= 1e-3) / len(even_diffs)
            dup_odd = sum(1 for d in odd_diffs if d <= 1e-3) / len(odd_diffs)
            return max(dup_even, dup_odd) >= 0.75 and min(dup_even, dup_odd) <= 0.35

        ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
        cmd = [
            ffmpeg_bin,
            "-v",
            "info",
            "-i",
            str(video_path),
            "-vf",
            "mpdecimate=hi=64*12:lo=64*5:frac=0.33,showinfo",
            "-frames:v",
            "60",
            "-f",
            "null",
            "-",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            text = (proc.stderr or "") + "\n" + (proc.stdout or "")
            kept = len(re.findall(r"Parsed_showinfo.*\bn:\s*\d+", text))
            if kept > 0 and kept <= 36:
                return True
        except Exception:
            pass
        return False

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
            mag_score = (
                1.0 if 3.0 <= mean_mag <= 15.0 else max(0.3, 1.0 - abs(mean_mag - 9.0) / 20.0)
            )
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
        use_cubic_ramp: bool = False,
    ) -> List[VideoSegment]:
        """Convert a SlowMotionCandidate into frame-accurate EDL VideoSegments."""
        if use_cubic_ramp:
            ramps = self.build_cubic_speed_ramp(candidate)
        else:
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
    def cubic_ease_in_out(t: float) -> float:
        """Standard cubic ease-in/ease-out curve on [0.0, 1.0]."""
        tc = float(np.clip(t, 0.0, 1.0))
        if tc < 0.5:
            return 4.0 * tc * tc * tc
        return 1.0 - ((-2.0 * tc + 2.0) ** 3) / 2.0

    @classmethod
    def compute_cubic_frame_map(
        cls,
        source_fps: float,
        output_fps: float,
        source_duration_sec: float,
        min_speed: float = 0.25,
        max_speed: float = 1.0,
    ) -> List[float]:
        """Remap output frame indices to monotonically increasing source frames using cubic easing."""
        if source_fps <= 0 or output_fps <= 0 or source_duration_sec <= 0:
            raise ValueError("source_fps, output_fps, and source_duration_sec must be positive")
        total_src_frames = max(1.0, source_duration_sec * source_fps)
        avg_speed = 0.5 * (min_speed + max_speed)
        est_out_dur = source_duration_sec / max(avg_speed, 0.1)
        n_out = max(2, int(round(est_out_dur * output_fps)))

        frame_map: List[float] = []
        src_cursor = 0.0
        dt_out = 1.0 / output_fps
        for k in range(n_out):
            u = k / max(n_out - 1, 1)
            # Bell-shaped slow-mo dip: starts at max_speed, eases to min_speed at u=0.5, eases back
            dip = cls.cubic_ease_in_out(1.0 - abs(2.0 * u - 1.0))
            speed = max_speed - (max_speed - min_speed) * dip
            frame_map.append(round(min(src_cursor, total_src_frames - 1.0), 4))
            src_cursor += dt_out * speed * source_fps
        return frame_map

    def build_cubic_speed_ramp(
        self,
        candidate: SlowMotionCandidate,
        num_steps: int = 5,
        min_speed: Optional[float] = None,
        max_speed: float = 1.0,
    ) -> List[SpeedRampSegment]:
        """Decompose a SlowMotionCandidate into cubic-eased SpeedRampSegments (down to 0.25-0.3x)."""
        steps = max(3, num_steps)
        s_min = float(
            np.clip(min_speed if min_speed is not None else candidate.recommended_speed, 0.25, 1.0)
        )
        s_max = float(np.clip(max_speed, s_min, 4.0))
        dur = candidate.end_sec - candidate.start_sec
        step_dur = dur / steps

        segments: List[SpeedRampSegment] = []
        for idx in range(steps):
            t0 = round(candidate.start_sec + idx * step_dur, 4)
            t1 = round(
                candidate.end_sec
                if idx == steps - 1
                else candidate.start_sec + (idx + 1) * step_dur,
                4,
            )
            if t1 <= t0:
                continue
            u_mid = (idx + 0.5) / steps
            dip = self.cubic_ease_in_out(1.0 - abs(2.0 * u_mid - 1.0))
            speed = round(float(np.clip(s_max - (s_max - s_min) * dip, 0.25, 4.0)), 3)
            phase: Literal["ramp_in", "slowmo_hold", "ramp_out", "constant"]
            if idx == 0:
                phase = "ramp_in"
            elif idx == steps - 1:
                phase = "ramp_out"
            else:
                phase = "slowmo_hold"
            segments.append(
                SpeedRampSegment(
                    phase=phase,
                    source_path=candidate.source_path,
                    start_sec=t0,
                    end_sec=t1,
                    speed_factor=speed,
                    use_minterpolate=candidate.use_minterpolate or speed < 0.5,
                    audio_mode=candidate.audio_mode,
                )
            )
        return segments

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


def snap_timestamps_to_beats(
    timestamps: List[float],
    beat_times: List[float],
    *,
    max_snap_s: float = 0.25,
) -> List[float]:
    """Snap each timestamp to the nearest beat within *max_snap_s* seconds."""
    if not beat_times or not timestamps:
        return list(timestamps)
    beats = sorted(beat_times)
    snapped: List[float] = []
    for t in timestamps:
        nearest = min(beats, key=lambda b: abs(b - t))
        if abs(nearest - t) <= max_snap_s:
            snapped.append(float(nearest))
        else:
            snapped.append(float(t))
    return snapped


def snap_speed_ramp_to_beats(
    start_s: float,
    end_s: float,
    beat_times: List[float],
    *,
    max_snap_s: float = 0.25,
) -> Tuple[float, float]:
    """Snap a speed-ramp ``(start_s, end_s)`` window to nearest beats, preserving order."""
    snapped = snap_timestamps_to_beats([start_s, end_s], beat_times, max_snap_s=max_snap_s)
    if len(snapped) == 2 and snapped[1] > snapped[0]:
        return snapped[0], snapped[1]
    return float(start_s), float(end_s)
