"""Opt-in beat-aware FFmpeg xfade and acrossfade transition planner."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from veas.models.creative import (
    TransitionDirective,
    TransitionPlan,
    TransitionPreset,
    TransitionPresetName,
)
from veas.models.edl import VideoSegment

TRANSITION_PRESETS: Dict[TransitionPresetName, TransitionPreset] = {
    "dissolve": TransitionPreset(
        name="dissolve",
        xfade_name="dissolve",
        default_duration_sec=0.50,
        audio_curve="tri",
        description="Classic narrative cross-dissolve",
    ),
    "smoothleft": TransitionPreset(
        name="smoothleft",
        xfade_name="smoothleft",
        default_duration_sec=0.40,
        audio_curve="qsin",
        description="Smooth horizontal slide left",
    ),
    "smoothright": TransitionPreset(
        name="smoothright",
        xfade_name="smoothright",
        default_duration_sec=0.40,
        audio_curve="qsin",
        description="Smooth horizontal slide right",
    ),
    "wipeleft": TransitionPreset(
        name="wipeleft",
        xfade_name="wipeleft",
        default_duration_sec=0.45,
        audio_curve="tri",
        description="Clean directional wipe",
    ),
    "fadeblack": TransitionPreset(
        name="fadeblack",
        xfade_name="fadeblack",
        default_duration_sec=0.60,
        audio_curve="exp",
        description="Dip to black between acts or scenes",
    ),
    "circleopen": TransitionPreset(
        name="circleopen",
        xfade_name="circleopen",
        default_duration_sec=0.55,
        audio_curve="qsin",
        description="Iris-open reveal",
    ),
    "zoomin": TransitionPreset(
        name="zoomin",
        xfade_name="zoomin",
        default_duration_sec=0.45,
        audio_curve="qsin",
        description="Punch-in energy transition",
    ),
    "radial": TransitionPreset(
        name="radial",
        xfade_name="radial",
        default_duration_sec=0.50,
        audio_curve="tri",
        description="Clock/radial sweep",
    ),
    "whip_pan": TransitionPreset(
        name="whip_pan",
        xfade_name="smoothleft",
        default_duration_sec=0.18,
        audio_curve="esin",
        description="High-energy whip pan",
    ),
    "luma_fade": TransitionPreset(
        name="luma_fade",
        xfade_name="fade",
        default_duration_sec=0.50,
        audio_curve="qsin",
        description="Smooth luminance crossfade",
    ),
}


class TransitionsEngine:
    """Strictly opt-in beat-aware xfade/acrossfade transition planner."""

    def get_preset(self, name: TransitionPresetName) -> TransitionPreset:
        """Return the curated TransitionPreset for a given preset name."""
        if name not in TRANSITION_PRESETS:
            raise ValueError(f"Unsupported transition preset: '{name}'")
        return TRANSITION_PRESETS[name]

    def plan_transitions(
        self,
        segments: Sequence[VideoSegment],
        *,
        enabled: bool = False,
        preset: TransitionPresetName = "dissolve",
        duration_sec: Optional[float] = None,
        beat_times: Optional[Sequence[float]] = None,
        snap_tolerance_sec: float = 0.25,
        task_id: str = "VEAS-03",
    ) -> TransitionPlan:
        """Compute an opt-in transition schedule between adjacent VideoSegments."""
        durations = [
            (seg.out_point_sec - seg.in_point_sec) / seg.speed_factor
            for seg in segments
        ]
        total_raw = sum(durations)

        if not enabled or len(segments) < 2:
            return TransitionPlan(
                task_id=task_id,
                enabled=False,
                directives=[],
                total_overlap_sec=0.0,
                effective_duration_sec=round(total_raw, 4),
            )

        preset_def = self.get_preset(preset)
        req_dur = duration_sec if duration_sec is not None else preset_def.default_duration_sec

        directives: List[TransitionDirective] = []
        total_overlap = 0.0
        cumulative = durations[0]
        prev_t = 0.0
        prev_offset = -1.0

        for idx in range(len(segments) - 1):
            left_seg = segments[idx]
            right_seg = segments[idx + 1]
            if idx > 0:
                cumulative = cumulative + durations[idx] - prev_t

            max_dur = 0.45 * min(durations[idx], durations[idx + 1])
            min_dur = min(0.05, max_dur)
            t_i = round(max(min_dur, min(req_dur, max_dur)), 3)
            nominal = cumulative - t_i
            offset = round(max(0.0, nominal), 3)
            beat_snapped = False

            if beat_times:
                candidates = [
                    b for b in beat_times if abs(b - nominal) <= snap_tolerance_sec
                ]
                if candidates:
                    nearest = min(candidates, key=lambda b: abs(b - nominal))
                    if nearest >= 0.05 and (idx == 0 or nearest > prev_offset):
                        snapped_t = round(
                            max(min_dur, min(cumulative - nearest, max_dur)), 3
                        )
                        snapped_offset = round(max(0.0, cumulative - snapped_t), 3)
                        if idx == 0 or snapped_offset > prev_offset:
                            t_i = snapped_t
                            offset = snapped_offset
                            beat_snapped = True

            directives.append(
                TransitionDirective(
                    from_segment_id=left_seg.segment_id,
                    to_segment_id=right_seg.segment_id,
                    preset=preset,
                    duration_sec=t_i,
                    offset_sec=offset,
                    audio_curve=preset_def.audio_curve,
                    beat_snapped=beat_snapped,
                )
            )
            prev_t = t_i
            prev_offset = offset
            total_overlap += t_i

        effective_duration = round(max(0.0, total_raw - total_overlap), 4)
        return TransitionPlan(
            task_id=task_id,
            enabled=True,
            directives=directives,
            total_overlap_sec=round(total_overlap, 4),
            effective_duration_sec=effective_duration,
        )

    def build_xfade_filter(
        self,
        directive: TransitionDirective,
        left_label: str,
        right_label: str,
        out_label: str,
    ) -> str:
        """Format an FFmpeg xfade filter link for two video pads."""
        xfade_name = self.get_preset(directive.preset).xfade_name
        return (
            f"[{left_label}][{right_label}]"
            f"xfade=transition={xfade_name}:duration={directive.duration_sec:.3f}"
            f":offset={directive.offset_sec:.3f}[{out_label}]"
        )

    def build_acrossfade_filter(
        self,
        directive: TransitionDirective,
        left_label: str,
        right_label: str,
        out_label: str,
    ) -> str:
        """Format an FFmpeg acrossfade filter link for two audio pads."""
        return (
            f"[{left_label}][{right_label}]"
            f"acrossfade=d={directive.duration_sec:.3f}"
            f":c1={directive.audio_curve}:c2={directive.audio_curve}[{out_label}]"
        )
