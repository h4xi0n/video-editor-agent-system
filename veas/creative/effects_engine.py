"""Opt-in pure-FFmpeg visual effects planner and filter builder."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence

from veas.models.creative import (
    EffectDirective,
    EffectPreset,
    EffectPresetName,
    EffectsPlan,
)

EFFECT_PRESETS: Dict[EffectPresetName, EffectPreset] = {
    "film_grain": EffectPreset(
        name="film_grain",
        scope="global",
        default_intensity=0.5,
        description="Organic temporal+uniform film grain noise",
    ),
    "vignette": EffectPreset(
        name="vignette",
        scope="global",
        default_intensity=0.5,
        description="Optical lens edge darkening vignette",
    ),
    "halation_glow": EffectPreset(
        name="halation_glow",
        scope="global",
        default_intensity=0.5,
        description="Highlight-isolated Gaussian bloom screen blend",
    ),
    "cinemascope": EffectPreset(
        name="cinemascope",
        scope="global",
        default_intensity=0.5,
        description="2.39:1 anamorphic letterbox matte bars",
    ),
    "chromatic_aberration": EffectPreset(
        name="chromatic_aberration",
        scope="global",
        default_intensity=0.5,
        description="Subtle RGB channel edge shift in planar RGB",
    ),
    "ken_burns": EffectPreset(
        name="ken_burns",
        scope="per_segment",
        default_intensity=0.5,
        description="Smooth animated zoom/pan across segment duration",
    ),
    "beat_flash": EffectPreset(
        name="beat_flash",
        scope="global",
        default_intensity=0.5,
        description="Beat-synchronized decaying brightness pulse",
    ),
    "handheld_micro": EffectPreset(
        name="handheld_micro",
        scope="per_segment",
        default_intensity=0.5,
        description="Organic 4% overscan handheld micro-motion",
    ),
}

_EFFECT_ORDER: List[EffectPresetName] = [
    "ken_burns",
    "handheld_micro",
    "halation_glow",
    "chromatic_aberration",
    "beat_flash",
    "film_grain",
    "vignette",
    "cinemascope",
]


class EffectsEngine:
    """Strictly opt-in pure-FFmpeg visual effects planner and filter builder."""

    def get_preset(self, name: EffectPresetName) -> EffectPreset:
        """Return the curated EffectPreset definition for a preset name."""
        if name not in EFFECT_PRESETS:
            raise ValueError(f"Unsupported effect preset: '{name}'")
        return EFFECT_PRESETS[name]

    def plan_effects(
        self,
        requested_presets: Sequence[EffectPresetName] = (),
        *,
        enabled: bool = False,
        intensities: Optional[Dict[str, float]] = None,
        beat_times: Optional[Sequence[float]] = None,
        task_id: str = "VEAS-03",
    ) -> EffectsPlan:
        """Build an opt-in EffectsPlan ordered deterministically by stage."""
        if not enabled or not requested_presets:
            return EffectsPlan(task_id=task_id, enabled=False, directives=[])

        seen: set[EffectPresetName] = set()
        unique_requested: List[EffectPresetName] = []
        for p in requested_presets:
            self.get_preset(p)
            if p not in seen:
                seen.add(p)
                unique_requested.append(p)

        ordered = [p for p in _EFFECT_ORDER if p in seen]
        for p in unique_requested:
            if p not in ordered:
                ordered.append(p)

        intensities = intensities or {}
        directives: List[EffectDirective] = []
        for preset_name in ordered:
            preset_def = self.get_preset(preset_name)
            intensity = float(intensities.get(preset_name, preset_def.default_intensity))
            intensity = max(0.0, min(1.0, intensity))
            params: Dict[str, float | str | bool] = {}
            if preset_name == "beat_flash" and beat_times:
                params["beat_times"] = ",".join(f"{float(t):.3f}" for t in beat_times)
            directives.append(
                EffectDirective(
                    preset=preset_name,
                    scope=preset_def.scope,
                    intensity=intensity,
                    params=params,
                )
            )

        return EffectsPlan(task_id=task_id, enabled=True, directives=directives)

    def build_screen_blend_chain(
        self,
        *,
        pad_prefix: str,
        sigma: float,
        opacity: float,
        luma_threshold: Optional[int] = 200,
        warmth: Optional[float] = None,
        enable_expr: Optional[str] = None,
    ) -> str:
        """Build a shared split -> highlight/blur -> screen-blend filter chain."""
        proc_stages: List[str] = []
        if luma_threshold is not None:
            proc_stages.append(f"lutyuv=y='if(gt(val,{luma_threshold}),val,0)'")
        proc_stages.append(f"gblur=sigma={sigma:.1f}")
        if warmth is not None and abs(warmth) > 1e-4:
            rs = max(-1.0, min(1.0, warmth * 0.35))
            gs = max(-1.0, min(1.0, warmth * 0.12))
            bs = max(-1.0, min(1.0, -warmth * 0.30))
            proc_stages.append(f"colorbalance=rs={rs:.2f}:gs={gs:.2f}:bs={bs:.2f}")

        blend_expr = f"blend=all_mode=screen:all_opacity={opacity:.2f}"
        if enable_expr:
            blend_expr += f":enable='{enable_expr}'"

        return (
            f"split[{pad_prefix}_base][{pad_prefix}_src];"
            f"[{pad_prefix}_src]{','.join(proc_stages)}[{pad_prefix}_blur];"
            f"[{pad_prefix}_base][{pad_prefix}_blur]{blend_expr}"
        )

    def build_effect_filter(
        self,
        directive: EffectDirective,
        *,
        width: int = 1920,
        height: int = 1080,
        fps: float = 60.0,
        duration_sec: float = 5.0,
        beat_times: Optional[Sequence[float]] = None,
        pad_prefix: str = "fx",
    ) -> str:
        """Compile a single EffectDirective into an FFmpeg libavfilter expression."""
        del fps  # Reserved for frame-rate-aware effects
        intensity = directive.intensity
        name = directive.preset

        if name == "film_grain":
            strength = 6 + int(round(14 * intensity))
            return f"noise=alls={strength}:allf=t+u"

        if name == "vignette":
            angle = (math.pi / 6.0) + intensity * (math.pi / 4.0)
            return f"vignette=angle={angle:.4f}:eval=init"

        if name == "halation_glow":
            sigma = 6.0 + 12.0 * intensity
            opacity = 0.15 + 0.40 * intensity
            return self.build_screen_blend_chain(
                pad_prefix=pad_prefix,
                sigma=sigma,
                opacity=opacity,
                luma_threshold=200,
            )

        if name == "cinemascope":
            aspect = float(directive.params.get("aspect_ratio", 2.39))
            return (
                f"drawbox=x=0:y=0:w=iw:h=(ih-iw/{aspect:.2f})/2:color=black:t=fill,"
                f"drawbox=x=0:y=ih-(ih-iw/{aspect:.2f})/2:w=iw:h=(ih-iw/{aspect:.2f})/2"
                f":color=black:t=fill"
            )

        if name == "chromatic_aberration":
            shift = max(1, round(1 + 4 * intensity))
            return f"format=gbrp,rgbashift=rh=-{shift}:bh={shift},format=yuv420p"

        if name == "ken_burns":
            zoom = 1.05 + 0.25 * intensity
            dur = max(0.1, float(duration_sec))
            return (
                f"scale=iw*{zoom:.3f}:-1,"
                f"crop=iw/{zoom:.3f}:ih/{zoom:.3f}:'(iw-ow)*t/{dur:.3f}':'(ih-oh)/2'"
            )

        if name == "beat_flash":
            resolved_beats: List[float] = []
            if beat_times is not None:
                resolved_beats = [float(b) for b in beat_times]
            elif isinstance(directive.params.get("beat_times"), str) and directive.params["beat_times"]:
                resolved_beats = [
                    float(x) for x in str(directive.params["beat_times"]).split(",") if x.strip()
                ]
            if not resolved_beats:
                return "null"
            amp = 0.08 + 0.22 * intensity
            terms = [
                f"between(t,{t:.3f},{t + 0.15:.3f})*(1-(t-{t:.3f})/0.15)"
                for t in resolved_beats
            ]
            return f"eq=brightness='{amp:.2f}*({'+'.join(terms)})'"

        if name == "handheld_micro":
            amp = 0.005 + 0.010 * intensity
            return (
                f"crop=iw*0.96:ih*0.96:"
                f"iw*0.02+iw*{amp:.4f}*sin(t*3.1):"
                f"ih*0.02+ih*{amp:.4f}*cos(t*2.7),"
                f"scale={width}:{height}"
            )

        raise ValueError(f"Unsupported effect preset: '{name}'")
