"""Opt-in beat-aware FFmpeg xfade and acrossfade transition planner."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Literal, Optional, Sequence

from veas.models.creative import (
    EditorialMode,
    EditorialProfile,
    FlareSpec,
    TransitionBackend,
    TransitionDirective,
    TransitionPlan,
    TransitionPreset,
    TransitionPresetName,
    TransitionSfxPresetName,
    TransitionSfxSpec,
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
    "flare_leak": TransitionPreset(
        name="flare_leak",
        xfade_name="fade",
        default_duration_sec=0.55,
        audio_curve="qsin",
        description="Optical light-leak flare crossfade",
    ),
    "cross_zoom": TransitionPreset(
        name="cross_zoom",
        xfade_name="zoomin",
        default_duration_sec=0.45,
        audio_curve="qsin",
        description="Motion-blurred cross-zoom punch transition",
    ),
    "directional_warp": TransitionPreset(
        name="directional_warp",
        xfade_name="smoothleft",
        default_duration_sec=0.35,
        audio_curve="esin",
        description="Directional warp slide transition",
    ),
    "glitch_displace": TransitionPreset(
        name="glitch_displace",
        xfade_name="pixelize",
        default_duration_sec=0.30,
        audio_curve="esin",
        description="Digital glitch displacement transition",
    ),
    "linear_blur": TransitionPreset(
        name="linear_blur",
        xfade_name="hblur",
        default_duration_sec=0.40,
        audio_curve="qsin",
        description="Directional linear blur crossfade",
    ),
    "hblur": TransitionPreset(
        name="hblur",
        xfade_name="hblur",
        default_duration_sec=0.40,
        audio_curve="qsin",
        description="Horizontal blur transition",
    ),
    "pixelize": TransitionPreset(
        name="pixelize",
        xfade_name="pixelize",
        default_duration_sec=0.45,
        audio_curve="tri",
        description="Pixelize mosaic transition",
    ),
    "diag_wipe": TransitionPreset(
        name="diag_wipe",
        xfade_name="diagtl",
        default_duration_sec=0.45,
        audio_curve="tri",
        description="Diagonal top-left wipe transition",
    ),
    "strip_transition": TransitionPreset(
        name="strip_transition",
        xfade_name="vertopen",
        default_duration_sec=0.65,
        audio_curve="qsin",
        description="Beat-synced creeping top/bottom strip bars with vertical smear",
    ),
    "wheel_portal": TransitionPreset(
        name="wheel_portal",
        xfade_name="zoomin",
        default_duration_sec=0.70,
        audio_curve="esin",
        description="Radial-blurred zoom through circular tyre/wheel portal",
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
        editorial_mode: EditorialMode = "uniform",
        editorial_profile: EditorialProfile = "default",
        backend: TransitionBackend | Literal["auto"] = "auto",
        preset: TransitionPresetName = "dissolve",
        duration_sec: Optional[float] = None,
        beat_times: Optional[Sequence[float]] = None,
        snap_tolerance_sec: float = 0.25,
        sfx_enabled: bool = False,
        sfx_preset: Optional[TransitionSfxPresetName] = None,
        sfx_source_path: Optional[Path] = None,
        sfx_gain_db: float = -6.0,
        flare_asset_path: Optional[Path] = None,
        task_id: str = "VEAS-03",
    ) -> TransitionPlan:
        """Compute an opt-in transition schedule between adjacent VideoSegments.

        When `editorial_mode == "auto"`, delegates to `TransitionDecider` for
        editorial cut-boundary classification (`hard_cut`, `j_cut`, `l_cut`, `transition`).
        When `sfx_enabled` or a non-`none` `sfx_preset` is provided, each directive
        receives a `TransitionSfxSpec` with a preset-appropriate `peak_offset_sec`.
        When `preset == "flare_leak"`, a `FlareSpec` is attached as well.
        """
        if editorial_profile == "beat_sync_reel":
            from veas.creative.transition_decider import BEAT_SYNC_REEL_FORBIDDEN_PRESETS

            if preset in BEAT_SYNC_REEL_FORBIDDEN_PRESETS:
                raise ValueError(
                    f"Transition preset '{preset}' is forbidden under editorial_profile='beat_sync_reel'"
                )
        if editorial_mode == "auto":
            from veas.creative.transition_decider import TransitionDecider

            return TransitionDecider().decide_transitions(
                segments,
                enabled=enabled,
                editorial_mode="auto",
                editorial_profile=editorial_profile,
                beat_times=beat_times,
                snap_tolerance_sec=snap_tolerance_sec,
                backend=backend,
                duration_sec=duration_sec,
                sfx_enabled=sfx_enabled,
                sfx_preset=sfx_preset,
                sfx_source_path=sfx_source_path,
                sfx_gain_db=sfx_gain_db,
                flare_asset_path=flare_asset_path,
                task_id=task_id,
            )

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

        preset_def = self.get_preset(preset)
        req_dur = duration_sec if duration_sec is not None else preset_def.default_duration_sec
        resolved_backend: TransitionBackend = (
            ("ffmpeg_custom" if preset in ("luma_fade", "whip_pan") else "ffmpeg_xfade")
            if backend == "auto"
            else backend
        )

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
                candidates = [b for b in beat_times if abs(b - nominal) <= snap_tolerance_sec]
                if candidates:
                    nearest = min(candidates, key=lambda b: abs(b - nominal))
                    if nearest >= 0.05 and (idx == 0 or nearest > prev_offset):
                        snapped_t = round(max(min_dur, min(cumulative - nearest, max_dur)), 3)
                        snapped_offset = round(max(0.0, cumulative - snapped_t), 3)
                        if idx == 0 or snapped_offset > prev_offset:
                            t_i = snapped_t
                            offset = snapped_offset
                            beat_snapped = True

            flare_spec: Optional[FlareSpec] = None
            if preset == "flare_leak":
                flare_spec = FlareSpec(
                    mode="overlay_asset" if flare_asset_path is not None else "procedural",
                    asset_path=flare_asset_path,
                )

            sfx_spec: Optional[TransitionSfxSpec] = None
            active_sfx = sfx_enabled or (sfx_preset is not None and sfx_preset != "none")
            if active_sfx and sfx_preset != "none":
                resolved_sfx_preset: TransitionSfxPresetName
                if sfx_preset is not None:
                    resolved_sfx_preset = sfx_preset
                elif preset == "flare_leak":
                    resolved_sfx_preset = "flare_shimmer"
                elif preset == "whip_pan":
                    resolved_sfx_preset = "whoosh_whip"
                else:
                    resolved_sfx_preset = "whoosh_soft"

                sfx_dur = round(max(0.20, t_i), 3)
                # Risers peak near the end of the sweep; sub impacts peak on the attack; whooshes/flares peak at midpoint
                peak_off = round(sfx_dur * 0.5, 3)
                if resolved_sfx_preset == "riser":
                    peak_off = round(sfx_dur * 0.85, 3)
                elif resolved_sfx_preset == "impact_sub":
                    peak_off = round(min(0.08, sfx_dur * 0.2), 3)

                sfx_spec = TransitionSfxSpec(
                    preset=resolved_sfx_preset,
                    source_path=sfx_source_path,
                    peak_offset_sec=peak_off,
                    gain_db=sfx_gain_db,
                    duration_sec=sfx_dur,
                )

            directives.append(
                TransitionDirective(
                    from_segment_id=left_seg.segment_id,
                    to_segment_id=right_seg.segment_id,
                    edit_type="transition",
                    backend=resolved_backend,
                    preset=preset,
                    duration_sec=t_i,
                    offset_sec=offset,
                    audio_curve=preset_def.audio_curve,
                    beat_snapped=beat_snapped,
                    sfx=sfx_spec,
                    flare=flare_spec,
                )
            )
            prev_t = t_i
            prev_offset = offset
            total_overlap += t_i

        effective_duration = round(max(0.0, total_raw - total_overlap), 4)
        return TransitionPlan(
            task_id=task_id,
            enabled=True,
            editorial_mode=editorial_mode,
            directives=directives,
            total_overlap_sec=round(total_overlap, 4),
            effective_duration_sec=effective_duration,
        )

    def build_custom_xfade_expr(self, preset: TransitionPresetName) -> Optional[str]:
        """Return an FFmpeg xfade=transition=custom expression for Tier A custom presets."""
        if preset == "luma_fade":
            # MLT-style smoothstep luminance wipe
            return "st(0,clip((a0(X,Y)/255-(1-P))/0.25+0.5,0,1));lerp(A,B,ld(0)*ld(0)*(3-2*ld(0)))"
        if preset == "whip_pan":
            # Smoothstep-eased directional whip-pan slide
            return (
                "st(0,P*P*(3-2*P));"
                "if(lt(X,W*(1-ld(0))),a0(min(W-1,X+W*ld(0)),Y),b0(max(0,X-W*(1-ld(0))),Y))"
            )
        if preset == "strip_transition":
            # Top/bottom bars snap in (17% -> 30%) and close in ~2 frames
            return "st(0,0.17+0.33*P*P*(3-2*P));if(lt(Y,H*ld(0))+gt(Y,H*(1-ld(0))),B,A)"
        if preset == "wheel_portal":
            # Circular portal zoom-through centered on frame
            return (
                "st(0,hypot(X-W/2,Y-H/2)/(hypot(W/2,H/2)+1e-5));"
                "st(1,clip((P-ld(0)*0.7)/0.3,0,1));"
                "lerp(A,B,ld(1)*ld(1)*(3-2*ld(1)))"
            )
        return None

    @staticmethod
    def build_strip_transition_filter(
        left_label: str,
        right_label: str,
        out_label: str,
        duration_sec: float = 0.65,
        offset_sec: float = 0.0,
    ) -> str:
        """Build a beat-synced strip_transition xfade filter with creeping top/bottom bars."""
        expr = "st(0,0.17+0.33*P*P*(3-2*P));if(lt(Y,H*ld(0))+gt(Y,H*(1-ld(0))),B,A)"
        return (
            f"[{left_label.strip('[]')}][{right_label.strip('[]')}]"
            f"xfade=transition=custom:duration={duration_sec:.3f}:offset={offset_sec:.3f}:expr='{expr}'"
            f"[{out_label.strip('[]')}]"
        )

    @staticmethod
    def build_wheel_portal_filter(
        left_label: str,
        right_label: str,
        out_label: str,
        center_x: float = 0.5,
        center_y: float = 0.5,
        duration_sec: float = 0.70,
        offset_sec: float = 0.0,
    ) -> str:
        """Build a wheel_portal xfade filter centered on normalized tyre coordinates (cx, cy)."""
        cx = max(0.0, min(1.0, center_x))
        cy = max(0.0, min(1.0, center_y))
        expr = (
            f"st(0,hypot(X-W*{cx:.3f},Y-H*{cy:.3f})/(hypot(W/2,H/2)+1e-5));"
            "st(1,clip((P-ld(0)*0.7)/0.3,0,1));"
            "lerp(A,B,ld(1)*ld(1)*(3-2*ld(1)))"
        )
        return (
            f"[{left_label.strip('[]')}][{right_label.strip('[]')}]"
            f"xfade=transition=custom:duration={duration_sec:.3f}:offset={offset_sec:.3f}:expr='{expr}'"
            f"[{out_label.strip('[]')}]"
        )

    @staticmethod
    def build_xfade_pair_filter(
        left_label: str,
        right_label: str,
        out_label: str,
        *,
        transition: str,
        duration_sec: float,
        offset_sec: float,
        timebase: str = "1/1000",
    ) -> str:
        """Build a standalone pairwise xfade filter with timebase/PTS normalization."""
        left_clean = left_label.strip("[]")
        right_clean = right_label.strip("[]")
        out_clean = out_label.strip("[]")
        return (
            f"[{left_clean}]settb={timebase},setpts=PTS-STARTPTS[v0];"
            f"[{right_clean}]settb={timebase},setpts=PTS-STARTPTS[v1];"
            f"[v0][v1]xfade=transition={transition}:duration={duration_sec:.3f}"
            f":offset={offset_sec:.3f}[{out_clean}]"
        )

    def build_xfade_filter(
        self,
        directive: TransitionDirective,
        left_label: str,
        right_label: str,
        out_label: str,
    ) -> str:
        """Format an FFmpeg xfade filter link (standard or Tier A custom expr) for two video pads."""
        if directive.backend == "ffmpeg_custom":
            custom_expr = self.build_custom_xfade_expr(directive.preset)
            if custom_expr is not None:
                return (
                    f"[{left_label}][{right_label}]"
                    f"xfade=transition=custom:duration={directive.duration_sec:.3f}"
                    f":offset={directive.offset_sec:.3f}:expr='{custom_expr}'[{out_label}]"
                )
        xfade_name = self.get_preset(directive.preset).xfade_name
        if xfade_name == "zoomin":
            left_clean = left_label.strip("[]")
            right_clean = right_label.strip("[]")
            out_clean = out_label.strip("[]")
            return (
                f"[{left_clean}]settb=1/1000[{left_clean}_tb];"
                f"[{right_clean}]settb=1/1000[{right_clean}_tb];"
                f"[{left_clean}_tb][{right_clean}_tb]"
                f"xfade=transition=zoomin:duration={directive.duration_sec:.3f}"
                f":offset={directive.offset_sec:.3f}[{out_clean}]"
            )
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
