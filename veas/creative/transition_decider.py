"""Deterministic editorial cut-boundary decision engine (hard cut, J/L split-edit, transition)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from veas.models.creative import (
    AcrossfadeCurve,
    BoundarySignals,
    EditorialMode,
    EditorialProfile,
    FlareSpec,
    Look01EditPlan,
    StorylinePlan,
    TransitionBackend,
    TransitionDirective,
    TransitionPlan,
    TransitionPresetName,
    TransitionSfxPresetName,
    TransitionSfxSpec,
)
from veas.models.edl import VideoSegment

BEAT_SYNC_REEL_FORBIDDEN_PRESETS: frozenset[str] = frozenset(
    {"whip_pan", "glitch_displace", "circleopen", "pixelize", "directional_warp"}
)

_PRESET_DEFAULT_DURATIONS: Dict[TransitionPresetName, float] = {
    "dissolve": 0.50,
    "smoothleft": 0.40,
    "smoothright": 0.40,
    "wipeleft": 0.45,
    "fadeblack": 0.60,
    "circleopen": 0.55,
    "zoomin": 0.45,
    "radial": 0.50,
    "whip_pan": 0.18,
    "luma_fade": 0.50,
    "flare_leak": 0.55,
    "cross_zoom": 0.45,
    "directional_warp": 0.35,
    "glitch_displace": 0.30,
    "linear_blur": 0.40,
    "hblur": 0.40,
    "pixelize": 0.45,
    "diag_wipe": 0.45,
    "strip_transition": 0.65,
    "wheel_portal": 0.70,
}

_PRESET_AUDIO_CURVES: Dict[TransitionPresetName, AcrossfadeCurve] = {
    "dissolve": "tri",
    "smoothleft": "qsin",
    "smoothright": "qsin",
    "wipeleft": "tri",
    "fadeblack": "exp",
    "circleopen": "qsin",
    "zoomin": "qsin",
    "radial": "tri",
    "whip_pan": "esin",
    "luma_fade": "qsin",
    "flare_leak": "qsin",
    "cross_zoom": "qsin",
    "directional_warp": "esin",
    "glitch_displace": "esin",
    "linear_blur": "qsin",
    "hblur": "qsin",
    "pixelize": "tri",
    "diag_wipe": "tri",
    "strip_transition": "qsin",
    "wheel_portal": "esin",
}


def _select_backend(
    preset: TransitionPresetName,
    requested: TransitionBackend | Literal["auto"],
) -> TransitionBackend:
    """Resolve deterministic synthesis backend for a transition preset."""
    if requested != "auto":
        return requested
    if preset in ("luma_fade", "whip_pan"):
        return "ffmpeg_custom"
    return "ffmpeg_xfade"


def _build_sfx_spec(
    preset: TransitionPresetName,
    duration_sec: float,
    sfx_enabled: bool,
    sfx_preset: Optional[TransitionSfxPresetName],
    sfx_source_path: Optional[Path],
    sfx_gain_db: float,
) -> Optional[TransitionSfxSpec]:
    active_sfx = sfx_enabled or (sfx_preset is not None and sfx_preset != "none")
    if not active_sfx or sfx_preset == "none":
        return None

    if sfx_preset is not None:
        resolved: TransitionSfxPresetName = sfx_preset
    elif preset == "flare_leak":
        resolved = "flare_shimmer"
    elif preset == "whip_pan":
        resolved = "whoosh_whip"
    else:
        resolved = "whoosh_soft"

    sfx_dur = round(max(0.20, duration_sec), 3)
    peak_off = round(sfx_dur * 0.5, 3)
    if resolved == "riser":
        peak_off = round(sfx_dur * 0.85, 3)
    elif resolved == "impact_sub":
        peak_off = round(min(0.08, sfx_dur * 0.2), 3)

    return TransitionSfxSpec(
        preset=resolved,
        source_path=sfx_source_path,
        peak_offset_sec=peak_off,
        gain_db=sfx_gain_db,
        duration_sec=sfx_dur,
    )


class TransitionDecider:
    """Zero-token deterministic editorial cut-boundary classifier.

    Classifies each adjacent clip boundary into:
    - ``transition``: Macro-boundaries (act change, high scene delta, strong beat drop, or uniform mode).
    - ``j_cut`` / ``l_cut``: Dialogue/speech overlap boundaries with audio-only lead/linger.
    - ``hard_cut``: Default intra-act continuity or micro-cut (< 1.2s) / clamped (< 0.10s) boundaries.
    """

    MICRO_CUT_MIN_SEG_SEC: float = 1.2
    MIN_OVERLAP_SEC: float = 0.10
    SCENE_DELTA_THRESHOLD: float = 0.60
    BEAT_ENERGY_THRESHOLD: float = 0.75
    SPLIT_EDIT_TARGET_SEC: float = 0.80
    SPLIT_EDIT_MAX_RATIO: float = 0.35
    TRANSITION_MAX_RATIO: float = 0.45

    def _extract_boundary_signals(
        self,
        idx: int,
        cut_time_sec: float,
        storyline_plan: Optional[StorylinePlan],
        scene_deltas: Optional[Sequence[float]],
        speech_intervals: Optional[Sequence[Tuple[float, float]]],
        beat_times: Optional[Sequence[float]],
        beat_energies: Optional[Sequence[float]],
        motion_magnitudes: Optional[Sequence[float]],
        boundary_signals: Optional[Sequence[BoundarySignals]],
        snap_tolerance_sec: float,
    ) -> BoundarySignals:
        if boundary_signals is not None and idx < len(boundary_signals):
            return boundary_signals[idx]

        act_boundary = False
        if storyline_plan is not None and idx + 1 < len(storyline_plan.beats):
            act_boundary = storyline_plan.beats[idx].act != storyline_plan.beats[idx + 1].act

        scene_delta = 0.0
        if scene_deltas is not None and idx < len(scene_deltas):
            scene_delta = max(0.0, min(1.0, float(scene_deltas[idx])))

        beat_strength = 0.0
        if beat_times:
            best_dist = snap_tolerance_sec + 1.0
            best_b_idx: Optional[int] = None
            for b_idx, b_t in enumerate(beat_times):
                dist = abs(b_t - cut_time_sec)
                if dist <= snap_tolerance_sec and dist < best_dist:
                    best_dist = dist
                    best_b_idx = b_idx
            if best_b_idx is not None and beat_energies and best_b_idx < len(beat_energies):
                beat_strength = max(0.0, min(1.0, float(beat_energies[best_b_idx])))

        motion_mag = 0.0
        if motion_magnitudes is not None and idx < len(motion_magnitudes):
            motion_mag = max(0.0, float(motion_magnitudes[idx]))

        left_trailing_speech = False
        right_leading_speech = False
        if speech_intervals:
            for s_start, s_end in speech_intervals:
                if s_start <= cut_time_sec and s_end >= cut_time_sec - 0.5:
                    left_trailing_speech = True
                if s_start <= cut_time_sec + 0.5 and s_end >= cut_time_sec:
                    right_leading_speech = True

        return BoundarySignals(
            boundary_index=idx,
            act_boundary=act_boundary,
            scene_delta=scene_delta,
            beat_strength=beat_strength,
            motion_magnitude=motion_mag,
            left_trailing_speech=left_trailing_speech,
            right_leading_speech=right_leading_speech,
        )

    def _select_macro_preset(
        self,
        sig: BoundarySignals,
        requested_preset: Optional[TransitionPresetName],
        editorial_profile: EditorialProfile = "default",
    ) -> TransitionPresetName:
        if editorial_profile == "beat_sync_reel":
            if requested_preset is not None:
                if requested_preset in BEAT_SYNC_REEL_FORBIDDEN_PRESETS:
                    raise ValueError(
                        f"Transition preset '{requested_preset}' is forbidden under editorial_profile='beat_sync_reel'"
                    )
                return requested_preset
            if sig.beat_strength >= self.BEAT_ENERGY_THRESHOLD:
                return "strip_transition"
            if sig.act_boundary:
                return "hblur"
            return "dissolve"

        if requested_preset is not None:
            return requested_preset
        if sig.motion_magnitude >= 0.70:
            return "whip_pan"
        if sig.act_boundary:
            return "fadeblack" if sig.scene_delta < 0.75 else "luma_fade"
        if sig.beat_strength >= self.BEAT_ENERGY_THRESHOLD:
            return "whip_pan" if sig.motion_magnitude >= 0.40 else "directional_warp"
        return "luma_fade"

    def decide_transitions(
        self,
        segments: Sequence[VideoSegment],
        *,
        enabled: bool = False,
        editorial_mode: EditorialMode = "auto",
        editorial_profile: EditorialProfile = "default",
        storyline_plan: Optional[StorylinePlan] = None,
        scene_deltas: Optional[Sequence[float]] = None,
        speech_intervals: Optional[Sequence[Tuple[float, float]]] = None,
        beat_times: Optional[Sequence[float]] = None,
        beat_energies: Optional[Sequence[float]] = None,
        motion_magnitudes: Optional[Sequence[float]] = None,
        boundary_signals: Optional[Sequence[BoundarySignals]] = None,
        preset: Optional[TransitionPresetName] = None,
        duration_sec: Optional[float] = None,
        snap_tolerance_sec: float = 0.25,
        backend: TransitionBackend | Literal["auto"] = "auto",
        sfx_enabled: bool = False,
        sfx_preset: Optional[TransitionSfxPresetName] = None,
        sfx_source_path: Optional[Path] = None,
        sfx_gain_db: float = -6.0,
        flare_asset_path: Optional[Path] = None,
        task_id: str = "VEAS-04",
    ) -> TransitionPlan:
        """Classify every cut boundary and return a deterministic TransitionPlan.

        When `enabled=False` or fewer than 2 segments are provided, returns an empty
        opt-in `TransitionPlan`.

        In `editorial_mode="auto"`, each boundary is classified in priority order:
        1. Micro-cut guard: adjacent segment < 1.2s forces `hard_cut`.
        2. Macro boundary (act transition, `scene_delta >= 0.60`, or beat energy
           `>= 0.75`): selects a stylized `transition` clamped to `0.45 * min(D_i, D_{i+1})`
           (falling back to `hard_cut` if `< 0.10s`), with optional beat snapping
           preserving strictly monotonic `offset_sec > prev_offset`.
        3. Speech proximity (`+/- 0.5s` around cut): selects `j_cut` or `l_cut`
           clamped to `0.35 * min(D_i, D_{i+1})` and `1.5s`.
        4. Default: `hard_cut`.

        In `editorial_mode="uniform"`, every boundary emits a `transition` directive.
        """
        durations = [(seg.out_point_sec - seg.in_point_sec) / seg.speed_factor for seg in segments]
        total_raw = sum(durations)

        if not enabled or len(segments) < 2:
            return TransitionPlan(
                task_id=task_id,
                enabled=False,
                editorial_mode=editorial_mode,
                directives=[],
                total_overlap_sec=0.0,
                effective_duration_sec=round(total_raw, 4),
            )

        directives: List[TransitionDirective] = []
        total_overlap = 0.0
        cumulative_v = durations[0]
        raw_cut_time = durations[0]
        prev_t = 0.0
        prev_offset = -1.0

        for idx in range(len(segments) - 1):
            left_seg = segments[idx]
            right_seg = segments[idx + 1]
            if idx > 0:
                cumulative_v = cumulative_v + durations[idx] - prev_t
                raw_cut_time += durations[idx]

            min_dur_pair = min(durations[idx], durations[idx + 1])
            sig = self._extract_boundary_signals(
                idx=idx,
                cut_time_sec=raw_cut_time,
                storyline_plan=storyline_plan,
                scene_deltas=scene_deltas,
                speech_intervals=speech_intervals,
                beat_times=beat_times,
                beat_energies=beat_energies,
                motion_magnitudes=motion_magnitudes,
                boundary_signals=boundary_signals,
                snap_tolerance_sec=snap_tolerance_sec,
            )

            is_uniform = editorial_mode == "uniform"
            is_micro_cut = not is_uniform and (
                durations[idx] < self.MICRO_CUT_MIN_SEG_SEC
                or durations[idx + 1] < self.MICRO_CUT_MIN_SEG_SEC
            )
            is_macro = is_uniform or (
                sig.act_boundary
                or sig.scene_delta >= self.SCENE_DELTA_THRESHOLD
                or sig.beat_strength >= self.BEAT_ENERGY_THRESHOLD
            )

            if is_micro_cut:
                directives.append(
                    TransitionDirective(
                        from_segment_id=left_seg.segment_id,
                        to_segment_id=right_seg.segment_id,
                        edit_type="hard_cut",
                        backend="ffmpeg_xfade",
                        preset="dissolve",
                        duration_sec=0.0,
                        offset_sec=round(max(0.0, cumulative_v), 3),
                        decision_rationale="micro-cut guard: adjacent clip < 1.2s",
                        decision_confidence=0.95,
                    )
                )
                prev_t = 0.0
                prev_offset = round(max(0.0, cumulative_v), 3)
                continue

            if is_macro:
                chosen_preset = self._select_macro_preset(
                    sig,
                    preset if (is_uniform or preset is not None) else None,
                    editorial_profile=editorial_profile,
                )
                req_dur = (
                    duration_sec
                    if duration_sec is not None
                    else _PRESET_DEFAULT_DURATIONS[chosen_preset]
                )
                max_dur = self.TRANSITION_MAX_RATIO * min_dur_pair
                t_i = round(min(req_dur, max_dur), 3)

                if not is_uniform and t_i < self.MIN_OVERLAP_SEC:
                    directives.append(
                        TransitionDirective(
                            from_segment_id=left_seg.segment_id,
                            to_segment_id=right_seg.segment_id,
                            edit_type="hard_cut",
                            backend="ffmpeg_xfade",
                            preset="dissolve",
                            duration_sec=0.0,
                            offset_sec=round(max(0.0, cumulative_v), 3),
                            decision_rationale="clamped transition overlap < 0.10s",
                            decision_confidence=0.90,
                        )
                    )
                    prev_t = 0.0
                    prev_offset = round(max(0.0, cumulative_v), 3)
                    continue

                if is_uniform:
                    min_dur = min(0.05, max_dur)
                    t_i = round(max(min_dur, min(req_dur, max_dur)), 3)

                nominal = cumulative_v - t_i
                offset = round(max(0.0, nominal), 3)
                beat_snapped = False

                if beat_times:
                    candidates = [b for b in beat_times if abs(b - nominal) <= snap_tolerance_sec]
                    if candidates:
                        nearest = min(candidates, key=lambda b: abs(b - nominal))
                        if nearest >= 0.05 and (idx == 0 or nearest > prev_offset):
                            min_snap = 0.05 if is_uniform else self.MIN_OVERLAP_SEC
                            snapped_t = round(
                                max(min_snap, min(cumulative_v - nearest, max_dur)), 3
                            )
                            snapped_offset = round(max(0.0, cumulative_v - snapped_t), 3)
                            if idx == 0 or snapped_offset > prev_offset:
                                t_i = snapped_t
                                offset = snapped_offset
                                beat_snapped = True

                flare_spec: Optional[FlareSpec] = None
                if chosen_preset == "flare_leak":
                    flare_spec = FlareSpec(
                        mode="overlay_asset" if flare_asset_path is not None else "procedural",
                        asset_path=flare_asset_path,
                    )

                sfx_spec = _build_sfx_spec(
                    preset=chosen_preset,
                    duration_sec=t_i,
                    sfx_enabled=sfx_enabled,
                    sfx_preset=sfx_preset,
                    sfx_source_path=sfx_source_path,
                    sfx_gain_db=sfx_gain_db,
                )

                rationale = (
                    "uniform editorial mode"
                    if is_uniform
                    else (
                        "act boundary"
                        if sig.act_boundary
                        else (
                            f"high visual delta ({sig.scene_delta:.2f})"
                            if sig.scene_delta >= self.SCENE_DELTA_THRESHOLD
                            else f"strong beat drop ({sig.beat_strength:.2f})"
                        )
                    )
                )

                directives.append(
                    TransitionDirective(
                        from_segment_id=left_seg.segment_id,
                        to_segment_id=right_seg.segment_id,
                        edit_type="transition",
                        backend=_select_backend(chosen_preset, backend),
                        preset=chosen_preset,
                        duration_sec=t_i,
                        offset_sec=offset,
                        audio_curve=_PRESET_AUDIO_CURVES[chosen_preset],
                        beat_snapped=beat_snapped,
                        decision_rationale=rationale,
                        decision_confidence=1.0 if is_uniform else 0.90,
                        sfx=sfx_spec,
                        flare=flare_spec,
                    )
                )
                prev_t = t_i
                prev_offset = offset
                total_overlap += t_i
                continue

            # Split-edit (J-cut / L-cut) for dialogue/speech continuity
            if sig.right_leading_speech or sig.left_trailing_speech:
                split_dur = round(
                    min(
                        1.5,
                        self.SPLIT_EDIT_MAX_RATIO * min_dur_pair,
                        max(0.5, self.SPLIT_EDIT_TARGET_SEC),
                    ),
                    3,
                )
                if split_dur < self.MIN_OVERLAP_SEC:
                    directives.append(
                        TransitionDirective(
                            from_segment_id=left_seg.segment_id,
                            to_segment_id=right_seg.segment_id,
                            edit_type="hard_cut",
                            backend="ffmpeg_xfade",
                            preset="dissolve",
                            duration_sec=0.0,
                            offset_sec=round(max(0.0, cumulative_v), 3),
                            decision_rationale="clamped split-edit overlap < 0.10s",
                            decision_confidence=0.85,
                        )
                    )
                    prev_t = 0.0
                    prev_offset = round(max(0.0, cumulative_v), 3)
                    continue

                if sig.right_leading_speech and not sig.left_trailing_speech:
                    directives.append(
                        TransitionDirective(
                            from_segment_id=left_seg.segment_id,
                            to_segment_id=right_seg.segment_id,
                            edit_type="j_cut",
                            backend="ffmpeg_xfade",
                            preset="dissolve",
                            duration_sec=0.0,
                            offset_sec=round(max(0.0, cumulative_v), 3),
                            audio_lead_sec=split_dur,
                            audio_linger_sec=0.0,
                            decision_rationale="incoming speech lead (J-cut)",
                            decision_confidence=0.85,
                        )
                    )
                else:
                    directives.append(
                        TransitionDirective(
                            from_segment_id=left_seg.segment_id,
                            to_segment_id=right_seg.segment_id,
                            edit_type="l_cut",
                            backend="ffmpeg_xfade",
                            preset="dissolve",
                            duration_sec=0.0,
                            offset_sec=round(max(0.0, cumulative_v), 3),
                            audio_lead_sec=0.0,
                            audio_linger_sec=split_dur,
                            decision_rationale="trailing dialogue carryover (L-cut)",
                            decision_confidence=0.85,
                        )
                    )
                prev_t = 0.0
                prev_offset = round(max(0.0, cumulative_v), 3)
                continue

            # Default: clean hard cut
            directives.append(
                TransitionDirective(
                    from_segment_id=left_seg.segment_id,
                    to_segment_id=right_seg.segment_id,
                    edit_type="hard_cut",
                    backend="ffmpeg_xfade",
                    preset="dissolve",
                    duration_sec=0.0,
                    offset_sec=round(max(0.0, cumulative_v), 3),
                    decision_rationale="intra-act narrative continuity (hard cut)",
                    decision_confidence=0.90,
                )
            )
            prev_t = 0.0
            prev_offset = round(max(0.0, cumulative_v), 3)

        effective_duration = round(max(0.0, total_raw - total_overlap), 4)
        return TransitionPlan(
            task_id=task_id,
            enabled=True,
            editorial_mode=editorial_mode,
            directives=directives,
            total_overlap_sec=round(total_overlap, 4),
            effective_duration_sec=effective_duration,
        )

    @staticmethod
    def validate_beat_sync_reel_plan(
        segments: Sequence[VideoSegment],
        directives: Sequence[TransitionDirective],
        *,
        bw_band_segment_ids: Sequence[str] = (),
        end_ramp_segment_ids: Sequence[str] = (),
        effect_presets: Sequence[str] = (),
    ) -> List[str]:
        """Validate a timeline against Look 01 beat_sync_reel editorial rules.

        Returns a list of violation messages (empty if valid).
        """
        violations: List[str] = []
        for d in directives:
            if d.preset in BEAT_SYNC_REEL_FORBIDDEN_PRESETS:
                violations.append(
                    f"Forbidden transition preset '{d.preset}' between "
                    f"{d.from_segment_id} -> {d.to_segment_id} in beat_sync_reel"
                )
        for fx in effect_presets:
            if fx in ("beat_flash", "whiteout_flash"):
                violations.append(f"Forbidden flash effect '{fx}' in beat_sync_reel")

        allowed_reuse = set(bw_band_segment_ids) | set(end_ramp_segment_ids)
        seen_sources: set[str] = set()
        for seg in segments:
            src = str(seg.source_path)
            if src in seen_sources and seg.segment_id not in allowed_reuse:
                violations.append(
                    f"Repeated source clip '{src}' on segment '{seg.segment_id}' "
                    "(only allowed for end speed-ramp or B&W band snippets)"
                )
            seen_sources.add(src)
        return violations

    @staticmethod
    def validate_look01_edit_plan(plan: Look01EditPlan) -> List[str]:
        """Validate a Look01EditPlan (edit.json) against beat_sync_reel editorial rules."""
        violations: List[str] = []
        seen_clips: set[str] = set()
        for seg in plan.segments:
            if seg.transition and seg.transition in BEAT_SYNC_REEL_FORBIDDEN_PRESETS:
                violations.append(
                    f"Segment '{seg.segment_id}' uses forbidden transition '{seg.transition}'"
                )
            for fx in seg.effects:
                if fx in ("beat_flash", "whiteout_flash"):
                    violations.append(f"Segment '{seg.segment_id}' uses forbidden effect '{fx}'")
            if seg.source_clip in seen_clips and not (seg.is_bw_band or seg.is_end_ramp):
                violations.append(
                    f"Repeated source_clip '{seg.source_clip}' on segment '{seg.segment_id}' "
                    "(only allowed when is_bw_band=True or is_end_ramp=True)"
                )
            seen_clips.add(seg.source_clip)
        return violations
