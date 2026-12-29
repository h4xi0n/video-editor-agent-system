"""Opt-in pure-FFmpeg visual effects planner and filter builder."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from veas.models.creative import (
    AnamorphicFlareCue,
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


def _bell_envelope(t: float, t_start: float, t_peak: float, t_end: float) -> float:
    """Smooth asymmetric cosine-bell envelope peaking at 1.0 at ``t_peak``."""
    if t <= t_start or t >= t_end:
        return 0.0
    if t <= t_peak:
        u = (t - t_start) / max(1e-6, t_peak - t_start)
        return float((0.5 * (1.0 - math.cos(math.pi * u))) ** 1.35)
    u = (t_end - t) / max(1e-6, t_end - t_peak)
    return float((0.5 * (1.0 - math.cos(math.pi * u))) ** 1.65)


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

    def build_rgb_halation_chain(
        self,
        *,
        pad_prefix: str,
        threshold: int = 175,
        sigma: float = 12.0,
        opacity: float = 0.28,
    ) -> str:
        """Build 35mm planar-RGB ``lutrgb`` + ``gblur`` + ``screen`` halation chain."""
        th = max(0, min(255, int(threshold)))
        return (
            f"format=gbrp,split[{pad_prefix}_base][{pad_prefix}_src];"
            f"[{pad_prefix}_src]lutrgb="
            f"r='if(gt(val,{th}),val-{th},0)':"
            f"g='if(gt(val,{th}),val-{th},0)':"
            f"b='if(gt(val,{th}),val-{th},0)',"
            f"gblur=sigma={sigma:.1f}[{pad_prefix}_glow];"
            f"[{pad_prefix}_base][{pad_prefix}_glow]"
            f"blend=all_mode=screen:all_opacity={opacity:.2f},format=yuv420p"
        )

    def build_screen_overlay_blend_filter(
        self,
        *,
        base_label: str,
        overlay_input_idx: int,
        out_label: str,
        fps: float = 50.0,
        opacity: float = 1.0,
        enable_expr: Optional[str] = None,
        pad_prefix: str = "flare",
    ) -> str:
        """Build a planar-RGB ``screen`` blend filter for a pre-rendered flare overlay."""
        base_clean = base_label.strip("[]")
        out_clean = out_label.strip("[]")
        blend_opts = f"all_mode=screen:all_opacity={opacity:.2f}"
        if enable_expr:
            blend_opts += f":enable='{enable_expr}'"
        return (
            f"[{overlay_input_idx}:v]setpts=PTS-STARTPTS,fps={fps:g},format=gbrp[{pad_prefix}_src];"
            f"[{base_clean}]format=gbrp[{pad_prefix}_base];"
            f"[{pad_prefix}_base][{pad_prefix}_src]blend={blend_opts},format=yuv420p[{out_clean}]"
        )

    def render_anamorphic_flare_overlay(
        self,
        out_path: Path,
        cues: Sequence[AnamorphicFlareCue],
        *,
        width: int = 1080,
        height: int = 1920,
        fps: int = 50,
        total_frames: int,
        ffmpeg_bin: Optional[str] = None,
    ) -> Path:
        """Render procedural anamorphic lens flares / light-leaks on pure black (lossless RGB)."""
        if total_frames <= 0:
            raise ValueError(f"total_frames must be positive, got {total_frames}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sw = max(2, width // 2)
        sh = max(2, height // 2)
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        xn = xx / float(sw)
        yn = yy / float(sh)
        aspect = height / float(max(1, width))

        rng = np.random.default_rng(2026)
        black_bytes = np.zeros((height, width, 3), dtype=np.uint8).tobytes()

        try:
            import cv2  # type: ignore[import-not-found]
        except ImportError:
            cv2 = None  # type: ignore[assignment]

        def _blur(img: np.ndarray, sx: float, sy: float) -> np.ndarray:
            if cv2 is not None:
                return cv2.GaussianBlur(img, (0, 0), sigmaX=sx, sigmaY=sy)
            from scipy.ndimage import gaussian_filter

            return np.stack(
                [gaussian_filter(img[..., c], sigma=(sy, sx)) for c in range(3)],
                axis=-1,
            ).astype(np.float32)

        def _resize(img: np.ndarray) -> np.ndarray:
            if cv2 is not None:
                return cv2.resize(img, (width, height), interpolation=cv2.INTER_CUBIC)
            from PIL import Image  # type: ignore[import-not-found]

            channels = [
                np.asarray(
                    Image.fromarray(img[..., c], mode="F").resize(
                        (width, height), Image.Resampling.BICUBIC
                    ),
                    dtype=np.float32,
                )
                for c in range(3)
            ]
            return np.stack(channels, axis=-1)

        bin_path = ffmpeg_bin or shutil.which("ffmpeg") or "ffmpeg"
        cmd = [
            bin_path,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-r",
            str(fps),
            "-fps_mode",
            "cfr",
            "-frames:v",
            str(total_frames),
            "-c:v",
            "libx264rgb",
            "-crf",
            "0",
            "-preset",
            "fast",
            "-an",
            str(out_path),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for frame_idx in range(total_frames):
                t = frame_idx / float(fps)
                active_cues = [c for c in cues if c.start_sec <= t <= c.end_sec]
                if not active_cues:
                    proc.stdin.write(black_bytes)
                    continue

                canvas = np.zeros((sh, sw, 3), dtype=np.float32)
                for cue in active_cues:
                    tint = np.array(cue.warm_tint, dtype=np.float32)
                    if cue.kind == "edge_leak":
                        dur = max(1e-6, cue.end_sec - cue.start_sec)
                        u = (t - cue.start_sec) / dur
                        env = (math.sin(math.pi * u) ** 1.15) * (
                            0.82 + 0.18 * math.sin(2.0 * math.pi * u * 2.0)
                        )
                        lx = 0.02 + 0.03 * math.sin(2.0 * math.pi * u)
                        ly = 0.10 + 0.03 * math.cos(2.0 * math.pi * u)
                        leak_tl = np.exp(-(((xn - lx) / 0.44) ** 2 + ((yn - ly) / 0.36) ** 2))
                        rx = 0.99 - 0.03 * math.cos(2.0 * math.pi * u)
                        ry = 0.23 + 0.04 * math.sin(2.0 * math.pi * u)
                        leak_tr = np.exp(-(((xn - rx) / 0.36) ** 2 + ((yn - ry) / 0.34) ** 2))
                        leak_rgb = (
                            leak_tl[..., None] * tint * cue.intensity
                            + leak_tr[..., None]
                            * np.array([1.0, 0.68, 0.30], dtype=np.float32)
                            * (cue.intensity * 0.68)
                        )
                        leak_rgb = _blur(leak_rgb, 14.0, 14.0)
                        canvas += leak_rgb * float(env)
                    else:
                        t_peak = (
                            cue.peak_sec
                            if cue.peak_sec is not None
                            else (cue.start_sec + cue.end_sec) * 0.5
                        )
                        env = _bell_envelope(t, cue.start_sec, t_peak, cue.end_sec)
                        p = (t - cue.start_sec) / max(1e-6, cue.end_sec - cue.start_sec)
                        xc = cue.start_x + (cue.end_x - cue.start_x) * p
                        yc = cue.center_y
                        r2 = (xn - xc) ** 2 + ((yn - yc) * aspect) ** 2
                        orb_core = np.exp(-r2 / (2.0 * 0.055 ** 2))
                        orb_halo = np.exp(-r2 / (2.0 * 0.22 ** 2))
                        streak_core = np.exp(
                            -(((yn - yc) / 0.009) ** 2 + ((xn - xc) / 0.68) ** 2)
                        )
                        streak_wide = np.exp(
                            -(((yn - yc) / 0.042) ** 2 + ((xn - 0.50) / 0.88) ** 2)
                        )
                        xg = 1.0 - xc
                        yg = 1.0 - yc
                        rg2 = (xn - xg) ** 2 + ((yn - yg) * aspect) ** 2
                        ghost = np.exp(-rg2 / (2.0 * 0.075 ** 2))

                        drop_rgb = (
                            orb_core[..., None]
                            * np.array([1.0, 0.86, 0.55], dtype=np.float32)
                            * 0.52
                            + orb_halo[..., None] * tint * 0.36
                            + streak_core[..., None]
                            * np.array([1.0, 0.78, 0.38], dtype=np.float32)
                            * 0.42
                            + streak_wide[..., None] * tint * 0.28
                            + ghost[..., None]
                            * np.array([0.95, 0.56, 0.22], dtype=np.float32)
                            * 0.14
                        )
                        drop_rgb = np.clip(drop_rgb, 0.0, 1.0)
                        drop_rgb = _blur(drop_rgb, 9.0, 6.0)
                        peak_max = max(float(drop_rgb.max()), 1e-6)
                        drop_rgb = drop_rgb * (cue.intensity / peak_max)
                        canvas += drop_rgb * float(env)

                canvas = np.clip(canvas, 0.0, 1.0)
                full_f32 = _resize(canvas)
                dither = rng.uniform(-0.35, 0.35, size=full_f32.shape).astype(np.float32)
                active_mask = full_f32 > (1.0 / 512.0)
                out_f32 = np.where(active_mask, full_f32 * 255.0 + dither, 0.0)
                out_u8 = np.clip(np.rint(out_f32), 0, 255).astype(np.uint8)
                proc.stdin.write(np.ascontiguousarray(out_u8).tobytes())

            proc.stdin.close()
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"FFmpeg flare generation failed with exit code {ret}")
        except Exception:
            proc.kill()
            proc.wait()
            raise

        return out_path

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
            if directive.params.get("colorspace", "yuv") == "gbrp":
                threshold = int(directive.params.get("threshold", 175))
                sigma = float(directive.params.get("sigma", 12.0))
                opacity = float(directive.params.get("opacity", 0.28))
                return self.build_rgb_halation_chain(
                    pad_prefix=pad_prefix,
                    threshold=threshold,
                    sigma=sigma,
                    opacity=opacity,
                )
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
            rh = int(directive.params["rh"]) if "rh" in directive.params else -shift
            bh = int(directive.params["bh"]) if "bh" in directive.params else shift
            enable_expr = directive.params.get("enable_expr")
            windows_str = directive.params.get("windows")
            if not enable_expr and isinstance(windows_str, str) and windows_str.strip():
                parts: List[str] = []
                for win in windows_str.split(","):
                    win = win.strip()
                    if not win:
                        continue
                    start_s, end_s = win.split(":", 1)
                    float(start_s)
                    float(end_s)
                    parts.append(f"between(t,{start_s.strip()},{end_s.strip()})")
                if parts:
                    enable_expr = "+".join(parts)
            if isinstance(enable_expr, str) and enable_expr.strip():
                return (
                    f"format=gbrp,rgbashift=rh={rh}:bh={bh}"
                    f":enable='{enable_expr.strip()}',format=yuv420p"
                )
            return f"format=gbrp,rgbashift=rh={rh}:bh={bh},format=yuv420p"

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
