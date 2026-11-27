"""Beat-synchronised pacing map generation from reference creative fingerprints."""

from __future__ import annotations

from typing import List

from veas.models.creative import PacingMap, PacingSegment, ReferenceAnalysis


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
