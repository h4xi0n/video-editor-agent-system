"""Beat-synchronised pacing map generation from reference creative fingerprints."""

from __future__ import annotations

from typing import Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np

from veas.models.creative import (
    BeatGridSegmentSpec,
    BeatGridTransitionSpec,
    PacingMap,
    PacingSegment,
    ReferenceAnalysis,
)


class PacingEngine:
    """Generates a prescriptive PacingMap for editorial assembly."""

    RHYTHM_PATTERNS: dict[str, float] = {
        "music-video": 1.0,
        "fast-paced": 2.0,
        "montage": 2.5,
        "documentary": 8.0,
        "cinematic": 5.0,
    }

    EMOTIONAL_ARC_CURVES: dict[str, list[float]] = {
        "hero": [0.2, 0.3, 0.5, 0.6, 0.8, 0.9, 1.0, 0.9, 0.8, 0.7],
        "journey": [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 0.9, 0.6],
        "reveal": [0.1, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0, 1.0, 0.8],
        "celebration": [0.6, 0.7, 0.8, 0.9, 1.0, 1.0, 0.9, 0.8, 0.9, 1.0],
        "tension": [0.3, 0.5, 0.6, 0.8, 0.9, 1.0, 0.9, 0.7, 0.5, 0.4],
        "inspirational": [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0],
        "tension-release": [0.2, 0.4, 0.6, 0.8, 1.0, 0.9, 0.7, 0.5, 0.3, 0.2],
    }

    def __init__(self, min_cut_interval_sec: float = 0.5) -> None:
        self.min_cut_interval_sec = min_cut_interval_sec

    def generate_pacing_map(
        self,
        reference: ReferenceAnalysis,
        target_duration_sec: float,
        arc_type: str = "hero",
    ) -> PacingMap:
        """Generate a full PacingMap calibrated to target_duration_sec."""
        pattern = self.select_rhythm_pattern(reference)
        beat_aligned = reference.audio.bpm > 60.0 and len(reference.audio.beat_times) > 0

        if beat_aligned:
            division = 1 if pattern in {"music-video"} else 2
            cut_points = self.beat_sync_cuts(
                reference.audio.beat_times,
                target_duration_sec=target_duration_sec,
                beat_division=division,
            )
        else:
            interval = max(self.min_cut_interval_sec, self.RHYTHM_PATTERNS.get(pattern, 5.0))
            cut_points = []
            t = interval
            while t <= target_duration_sec - 0.5:
                cut_points.append(round(t, 4))
                t += interval

        segments = self._map_emotional_arc(
            arc_type=arc_type,
            duration=target_duration_sec,
            cut_points=cut_points,
            base_pattern=pattern,
        )

        return PacingMap(
            segments=segments,
            total_duration_sec=target_duration_sec,
            beat_aligned=beat_aligned,
            bpm=reference.audio.bpm,
        )

    def beat_sync_cuts(
        self,
        beat_times: List[float],
        target_duration_sec: float,
        beat_division: int = 1,
    ) -> List[float]:
        """Snap cut points to beat onsets within target_duration_sec."""
        if not beat_times or target_duration_sec <= 0.0:
            return []

        max_time = target_duration_sec - 0.5 if target_duration_sec > 1.0 else target_duration_sec
        valid_beats = [t for t in sorted(beat_times) if 0.0 < t <= max_time]
        step = max(1, beat_division)
        subsampled = valid_beats[::step]

        filtered: List[float] = []
        for t in subsampled:
            if not filtered or (t - filtered[-1]) >= self.min_cut_interval_sec - 1e-6:
                filtered.append(t)
        return filtered

    def select_rhythm_pattern(self, reference: ReferenceAnalysis) -> str:
        """Map ReferenceAnalysis.cut_rhythm_class to a RHYTHM_PATTERNS key."""
        mapping = {
            "music-video": "music-video",
            "fast": "fast-paced",
            "moderate": "cinematic",
            "slow": "documentary",
        }
        return mapping.get(reference.cut_rhythm_class, "cinematic")

    def _map_emotional_arc(
        self,
        arc_type: str,
        duration: float,
        cut_points: List[float],
        base_pattern: str = "cinematic",
    ) -> List[PacingSegment]:
        """Assign energy levels and rhythm patterns to segments using the arc curve."""
        curve = self.EMOTIONAL_ARC_CURVES.get(arc_type, self.EMOTIONAL_ARC_CURVES["hero"])

        if not cut_points:
            # Partition into 4 equal arc zones when no cut points are present
            n_zones = 4
            zone_dur = duration / n_zones
            boundaries = [(i * zone_dur, (i + 1) * zone_dur) for i in range(n_zones)]
        else:
            pts = [0.0] + [c for c in cut_points if 0.0 < c < duration] + [duration]
            boundaries = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1) if pts[i + 1] > pts[i]]

        n_segs = len(boundaries)
        segments: List[PacingSegment] = []
        for i, (start_s, end_s) in enumerate(boundaries):
            # Linearly interpolate energy from the 10-point curve
            pos = (i / max(1, n_segs - 1)) * (len(curve) - 1)
            lo = int(pos)
            hi = min(lo + 1, len(curve) - 1)
            frac = pos - lo
            energy = curve[lo] * (1.0 - frac) + curve[hi] * frac
            energy = float(max(0.0, min(1.0, round(energy, 4))))

            seg_cuts = [c for c in cut_points if start_s <= c <= end_s]
            segments.append(
                PacingSegment(
                    start_sec=start_s,
                    end_sec=end_s,
                    cut_points=seg_cuts,
                    rhythm_pattern=base_pattern,
                    energy_level=energy,
                )
            )
        return segments

    def compute_cumulative_beat_grid(
        self,
        cut_times_sec: Sequence[float],
        total_duration_sec: float,
        *,
        fps: int = 50,
        transition_d_frames: Optional[Dict[int, int]] = None,
    ) -> Tuple[List[BeatGridSegmentSpec], Dict[int, BeatGridTransitionSpec], int]:
        """Quantize cut boundaries cumulatively to exact integer frames with zero drift."""
        if total_duration_sec <= 0.0:
            raise ValueError(f"total_duration_sec must be positive, got {total_duration_sec}")
        if fps <= 0:
            raise ValueError(f"fps must be positive, got {fps}")

        total_frames = int(round(total_duration_sec * fps))
        internal_cuts = sorted({float(t) for t in cut_times_sec if 0.0 < float(t) < total_duration_sec})
        end_times = internal_cuts + [float(total_duration_sec)]
        n_shots = len(end_times)

        trans_map = dict(transition_d_frames or {})
        for b_idx, d_val in trans_map.items():
            if b_idx < 1 or b_idx >= n_shots:
                raise ValueError(
                    f"Transition boundary_index {b_idx} out of range [1, {n_shots - 1}]"
                )
            if d_val <= 0:
                raise ValueError(f"d_frames must be positive for boundary {b_idx}, got {d_val}")

        head_exts = [0] * n_shots
        tail_exts = [0] * n_shots
        for b_idx, d_val in sorted(trans_map.items()):
            tail_ext = d_val // 2
            head_ext = d_val - tail_ext
            tail_exts[b_idx - 1] += tail_ext
            head_exts[b_idx] += head_ext

        segments: List[BeatGridSegmentSpec] = []
        cum_end_frames: List[int] = []
        prev_end_frame = 0
        prev_t = 0.0

        for i, t_end in enumerate(end_times):
            end_frame = total_frames if i == n_shots - 1 else int(round(t_end * fps))
            nominal_frames = max(1, end_frame - prev_end_frame)
            actual_frames = nominal_frames + head_exts[i] + tail_exts[i]
            zoom_mode: Literal["opener_pull_out", "ease_out_in", "ease_out_out"]
            if i == 0:
                zoom_mode = "opener_pull_out"
            elif i % 2 == 0:
                zoom_mode = "ease_out_in"
            else:
                zoom_mode = "ease_out_out"

            segments.append(
                BeatGridSegmentSpec(
                    shot_index=i,
                    timeline_start_sec=round(prev_t, 6),
                    timeline_end_sec=round(t_end, 6),
                    nominal_frames=nominal_frames,
                    head_ext_frames=head_exts[i],
                    tail_ext_frames=tail_exts[i],
                    actual_frames=actual_frames,
                    kinetic_zoom=zoom_mode,
                )
            )
            cum_end_frames.append(end_frame)
            prev_end_frame = end_frame
            prev_t = t_end

        transitions: Dict[int, BeatGridTransitionSpec] = {}
        for b_idx, d_val in sorted(trans_map.items()):
            seg_a = segments[b_idx - 1]
            seg_b = segments[b_idx]
            pair_offset_frames = seg_a.actual_frames - d_val
            pair_total_frames = seg_a.actual_frames + seg_b.actual_frames - d_val
            head_ext_b = d_val - (d_val // 2)
            global_start_frame = max(0, cum_end_frames[b_idx - 1] - head_ext_b)
            transitions[b_idx] = BeatGridTransitionSpec(
                boundary_index=b_idx,
                d_frames=d_val,
                duration_sec=round(d_val / float(fps), 6),
                pair_offset_frames=pair_offset_frames,
                pair_offset_sec=round(pair_offset_frames / float(fps), 6),
                global_start_frame=global_start_frame,
                pair_total_frames=pair_total_frames,
            )

        return segments, transitions, total_frames


def compute_energy_curve(
    samples: np.ndarray,
    sample_rate: int,
    *,
    hop_length: int = 512,
    n_fft: int = 2048,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute a normalized [0, 1] RMS energy curve and corresponding frame timestamps."""
    if samples.size == 0 or sample_rate <= 0:
        return np.zeros(0, dtype=np.float64), np.zeros(0, dtype=np.float64)

    mono = samples.astype(np.float64, copy=False)
    if mono.ndim > 1:
        mono = np.mean(mono, axis=1)

    win = max(1, min(n_fft, mono.size))
    hop = max(1, hop_length)
    num_frames = 1 + max(0, (mono.size - win) // hop)
    energies = np.empty(num_frames, dtype=np.float64)
    for i in range(num_frames):
        start = i * hop
        frame = mono[start : start + win]
        energies[i] = float(np.sqrt(np.mean(frame * frame) + 1e-12))

    max_e = float(np.max(energies)) if energies.size > 0 else 0.0
    if max_e > 0.0:
        energies = energies / max_e

    times = (np.arange(num_frames, dtype=np.float64) * hop) / float(sample_rate)
    return times, energies


def segment_energy_phases(
    times_s: np.ndarray,
    energy: np.ndarray,
    *,
    high_threshold: float = 0.65,
    low_threshold: float = 0.35,
) -> List[Tuple[float, float, str]]:
    """Segment an energy curve into contiguous ``(start_s, end_s, phase_label)`` spans."""
    if times_s.size == 0 or energy.size == 0:
        return []

    n = min(times_s.size, energy.size)
    labels: List[str] = []
    for i in range(n):
        val = float(energy[i])
        if val >= high_threshold:
            labels.append("high")
        elif val <= low_threshold:
            labels.append("low")
        else:
            labels.append("medium")

    dt = float(times_s[1] - times_s[0]) if n > 1 else 0.0
    phases: List[Tuple[float, float, str]] = []
    start_idx = 0
    for i in range(1, n):
        if labels[i] != labels[start_idx]:
            phases.append((float(times_s[start_idx]), float(times_s[i]), labels[start_idx]))
            start_idx = i
    end_t = float(times_s[n - 1]) + dt
    phases.append((float(times_s[start_idx]), end_t, labels[start_idx]))
    return phases
