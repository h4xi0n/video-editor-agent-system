"""Opt-in Overlay Engine: PiP, watermarks, timed lower-thirds, and blend-mode FX."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from veas.creative.font_manager import FontManager, detect_scripts, has_indic_script
from veas.creative.text_renderer import TextRenderer
from veas.models.creative import (
    OverlayDirective,
    OverlayPlan,
    OverlayType,
)
from veas.utils.paths import sanitize_ffmpeg_filter_path


class MissingDependencyError(RuntimeError):
    """Raised when an optional dependency (e.g. rembg for [segmentation]) is not installed."""


DEFAULT_Z_ORDER: Dict[OverlayType, int] = {
    "blend_fx": 0,
    "bw_band": 0,
    "pip": 1,
    "cutout_ride_in": 1,
    "lower_third": 2,
    "watermark": 3,
}

_BLEND_MODE_MAP: Dict[str, str] = {
    "screen": "screen",
    "overlay": "overlay",
    "lighten": "lighten",
    "add": "addition",
    "multiply": "multiply",
}


def _escape_drawtext(text: str) -> str:
    """Escape text for safe inclusion in FFmpeg drawtext filter expressions."""
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")


class OverlayEngine:
    """Strict opt-in visual overlay compositing engine."""

    def __init__(
        self,
        font_manager: Optional[FontManager] = None,
        text_renderer: Optional[TextRenderer] = None,
    ) -> None:
        self.font_manager = font_manager
        self.text_renderer = text_renderer

    def prepare_directive(self, directive: OverlayDirective) -> OverlayDirective:
        """Render Indic or styled lower-third text to a cached RGBA PNG when required."""
        if directive.overlay_type != "lower_third" or directive.source_path is not None:
            return directive

        combined_text = f"{directive.text or ''} {directive.subtitle_text or ''}".strip()
        indic_present = has_indic_script(combined_text)
        needs_png = (
            directive.render_as_png
            or directive.style_profile is not None
            or indic_present
            or directive.font_family is not None
        )
        if not needs_png:
            return directive

        fm = self.font_manager or FontManager()
        tr = self.text_renderer or TextRenderer()
        script = directive.script or detect_scripts(combined_text)
        font_class = directive.style_profile.font_class if directive.style_profile else None
        font_entry, warning = fm.resolve_font(
            font_path=directive.font_path,
            font_family=directive.font_family,
            script=script,
            font_class=font_class,
        )
        if font_entry.local_path is None:
            raise RuntimeError(f"Resolved font '{font_entry.family}' has no local_path")

        png_path = tr.render_text_png(
            directive.text or "",
            font_entry.local_path,
            directive.style_profile,
            subtitle_text=directive.subtitle_text,
            script=script,
        )
        return directive.model_copy(
            update={
                "source_path": str(png_path),
                "script": script,
                "render_as_png": True,
                "license_warning": warning or directive.license_warning,
            }
        )

    def plan_overlays(
        self,
        directives: Sequence[OverlayDirective] = (),
        *,
        enabled: bool = False,
        task_id: str = "VEAS-04",
    ) -> OverlayPlan:
        """Create a deterministically z-ordered OverlayPlan.

        Returns an empty disabled OverlayPlan unless `enabled=True` and `directives`
        is non-empty.
        """
        if not enabled or not directives:
            return OverlayPlan(task_id=task_id, enabled=False, directives=[])

        prepared = [self.prepare_directive(d) for d in directives]
        indexed = list(enumerate(prepared))
        indexed.sort(
            key=lambda item: (
                item[1].z_index,
                DEFAULT_Z_ORDER[item[1].overlay_type],
                item[0],
            )
        )
        sorted_directives = [item[1] for item in indexed]
        return OverlayPlan(
            task_id=task_id,
            enabled=True,
            directives=sorted_directives,
        )

    @staticmethod
    def _resolve_xy(directive: OverlayDirective) -> Tuple[str, str]:
        """Resolve FFmpeg overlay x, y coordinate expressions from position & margin."""
        m = directive.margin_px
        pos = directive.position
        if pos == "top_left":
            return str(m), str(m)
        if pos == "top_right":
            return f"W-w-{m}", str(m)
        if pos == "bottom_left":
            return str(m), f"H-h-{m}"
        if pos == "bottom_right":
            return f"W-w-{m}", f"H-h-{m}"
        if pos == "center":
            return "(W-w)/2", "(H-h)/2"
        # custom
        return str(directive.custom_x or 0), str(directive.custom_y or 0)

    @staticmethod
    def _build_enable_clause(directive: OverlayDirective) -> str:
        """Build optional FFmpeg `enable='...'` expression for timed overlays."""
        if directive.end_sec is not None:
            return f"enable='between(t,{directive.start_sec:.3f},{directive.end_sec:.3f})'"
        if directive.start_sec > 0.0:
            return f"enable='gte(t,{directive.start_sec:.3f})'"
        return ""

    def build_overlay_filter(
        self,
        directive: OverlayDirective,
        *,
        base_label: str,
        overlay_input_idx: Optional[int],
        out_label: str,
        target_width: int = 1920,
        target_height: int = 1080,
        target_fps: float = 30.0,
        pad_prefix: str = "ov0",
    ) -> str:
        """Compile a single OverlayDirective into an FFmpeg filtergraph chain."""
        x_expr, y_expr = self._resolve_xy(directive)
        enable_clause = self._build_enable_clause(directive)
        base_ref = f"[{base_label.strip('[]')}]"
        out_ref = f"[{out_label.strip('[]')}]"

        if directive.overlay_type == "pip":
            if overlay_input_idx is None:
                raise ValueError("pip overlay requires overlay_input_idx")
            scaled_w = max(2, round(target_width * directive.scale_width_ratio))
            if scaled_w % 2 != 0:
                scaled_w += 1
            prep_parts = [f"scale={scaled_w}:-2"]
            if directive.start_sec > 0.0:
                prep_parts.append(f"setpts=PTS-STARTPTS+{directive.start_sec:.3f}/TB")
            else:
                prep_parts.append("setpts=PTS-STARTPTS")
            prep_pad = f"[{pad_prefix}_pip]"
            prep_chain = f"[{overlay_input_idx}:v]{','.join(prep_parts)}{prep_pad}"

            ov_opts = [f"x={x_expr}", f"y={y_expr}"]
            if enable_clause:
                ov_opts.append(enable_clause)
            ov_opts.append("eof_action=pass")
            comp_chain = f"{base_ref}{prep_pad}overlay={':'.join(ov_opts)}{out_ref}"
            return f"{prep_chain};{comp_chain}"

        if directive.overlay_type == "watermark":
            if overlay_input_idx is None:
                raise ValueError("watermark overlay requires overlay_input_idx")
            scaled_w = max(2, round(target_width * directive.scale_width_ratio))
            if scaled_w % 2 != 0:
                scaled_w += 1
            prep_parts = [f"scale={scaled_w}:-2", "format=rgba"]
            if directive.opacity < 1.0:
                prep_parts.append(f"colorchannelmixer=aa={directive.opacity:.2f}")
            prep_pad = f"[{pad_prefix}_wm]"
            prep_chain = f"[{overlay_input_idx}:v]{','.join(prep_parts)}{prep_pad}"

            ov_opts = [f"x={x_expr}", f"y={y_expr}"]
            if enable_clause:
                ov_opts.append(enable_clause)
            ov_opts.append("eof_action=repeat")
            comp_chain = f"{base_ref}{prep_pad}overlay={':'.join(ov_opts)}{out_ref}"
            return f"{prep_chain};{comp_chain}"

        if directive.overlay_type == "lower_third":
            if directive.source_path is not None:
                if overlay_input_idx is None:
                    raise ValueError("graphic lower_third overlay requires overlay_input_idx")
                prep_parts = ["format=rgba"]
                if directive.opacity < 1.0:
                    prep_parts.append(f"colorchannelmixer=aa={directive.opacity:.2f}")
                prep_pad = f"[{pad_prefix}_l3]"
                prep_chain = f"[{overlay_input_idx}:v]{','.join(prep_parts)}{prep_pad}"

                ov_opts = [f"x={x_expr}", f"y={y_expr}"]
                if enable_clause:
                    ov_opts.append(enable_clause)
                ov_opts.append("eof_action=pass")
                comp_chain = f"{base_ref}{prep_pad}overlay={':'.join(ov_opts)}{out_ref}"
                return f"{prep_chain};{comp_chain}"

            # Procedural drawtext lower-third
            escaped_title = _escape_drawtext(directive.text or "")
            m = directive.margin_px
            dt_opts = [
                f"text='{escaped_title}'",
                "fontsize=36",
                "fontcolor=white",
                "box=1",
                "boxcolor=black@0.65",
                "boxborderw=14",
                f"x={m}",
                f"y=h-th-{m}",
            ]
            if directive.font_path:
                escaped_font = sanitize_ffmpeg_filter_path(directive.font_path)
                dt_opts.append(f"fontfile={escaped_font}")
            if enable_clause:
                dt_opts.append(enable_clause)

            draw_chain = f"drawtext={':'.join(dt_opts)}"
            if directive.subtitle_text:
                escaped_sub = _escape_drawtext(directive.subtitle_text)
                sub_opts = [
                    f"text='{escaped_sub}'",
                    "fontsize=24",
                    "fontcolor=white@0.9",
                    "box=1",
                    "boxcolor=black@0.55",
                    "boxborderw=10",
                    f"x={m}",
                    f"y=h-th-{max(0, m - 44)}",
                ]
                if directive.font_path:
                    sub_opts.append(f"fontfile={sanitize_ffmpeg_filter_path(directive.font_path)}")
                if enable_clause:
                    sub_opts.append(enable_clause)
                draw_chain = f"{draw_chain},drawtext={':'.join(sub_opts)}"

            return f"{base_ref}{draw_chain}{out_ref}"

        if directive.overlay_type == "cutout_ride_in":
            if overlay_input_idx is None:
                raise ValueError("cutout_ride_in overlay requires overlay_input_idx")
            return self.build_cutout_ride_in_filter(
                base_label=base_label,
                cutout_input_idx=overlay_input_idx,
                out_label=out_label,
                start_sec=directive.start_sec,
                end_sec=directive.end_sec,
                pad_prefix=pad_prefix,
            )

        if directive.overlay_type == "bw_band":
            return self.build_bw_band_filter(
                base_label=base_label,
                out_label=out_label,
                start_sec=directive.start_sec,
                end_sec=directive.end_sec or (directive.start_sec + 1.2),
                target_height=target_height,
                pad_prefix=pad_prefix,
            )

        # blend_fx
        if overlay_input_idx is None:
            raise ValueError("blend_fx overlay requires overlay_input_idx")
        ffmpeg_mode = _BLEND_MODE_MAP.get(directive.blend_mode, directive.blend_mode)
        fx_parts = [
            f"scale={target_width}:{target_height}",
            f"fps={target_fps}",
            "setsar=1",
            "format=yuv420p",
        ]
        if directive.start_sec > 0.0:
            fx_parts.append(f"setpts=PTS-STARTPTS+{directive.start_sec:.3f}/TB")
        else:
            fx_parts.append("setpts=PTS-STARTPTS")
        fx_parts.append("tpad=stop_mode=clone:stop_duration=3600")
        fx_pad = f"[{pad_prefix}_fx]"
        fx_chain = f"[{overlay_input_idx}:v]{','.join(fx_parts)}{fx_pad}"

        base_yuv_pad = f"[{pad_prefix}_base]"
        base_prep = f"{base_ref}format=yuv420p{base_yuv_pad}"

        blend_opts = [
            f"all_mode={ffmpeg_mode}",
            f"all_opacity={directive.opacity:.2f}",
        ]
        if enable_clause:
            blend_opts.append(enable_clause)
        comp_chain = f"{base_yuv_pad}{fx_pad}blend={':'.join(blend_opts)}{out_ref}"
        return f"{fx_chain};{base_prep};{comp_chain}"

    def compile_overlay_plan(
        self,
        plan: OverlayPlan,
        *,
        base_label: str,
        start_input_idx: int,
        target_width: int = 1920,
        target_height: int = 1080,
        target_fps: float = 30.0,
    ) -> Tuple[List[str], List[Tuple[Path, bool]], str]:
        """Compile all directives in an OverlayPlan into filter chains and extra inputs.

        Returns:
            (filter_chains, extra_inputs_with_loop_flag, final_video_label)
        """
        if not plan.enabled or not plan.directives:
            return [], [], base_label

        chains: List[str] = []
        extra_inputs: List[Tuple[Path, bool]] = []
        curr_label = base_label
        curr_input_idx = start_input_idx

        for idx, raw_directive in enumerate(plan.directives):
            directive = self.prepare_directive(raw_directive)
            ov_input_idx: Optional[int] = None
            if directive.source_path is not None:
                ov_input_idx = curr_input_idx
                is_still = directive.overlay_type in ("watermark", "lower_third")
                extra_inputs.append((Path(directive.source_path), is_still))
                curr_input_idx += 1

            next_label = "[vov]" if idx == len(plan.directives) - 1 else f"[vov_{idx}]"
            chains.append(
                self.build_overlay_filter(
                    directive,
                    base_label=curr_label,
                    overlay_input_idx=ov_input_idx,
                    out_label=next_label,
                    target_width=target_width,
                    target_height=target_height,
                    target_fps=target_fps,
                    pad_prefix=f"ov{idx}",
                )
            )
            curr_label = next_label

        return chains, extra_inputs, curr_label

    @staticmethod
    def extract_cutout_masks(
        frames: Sequence[np.ndarray],
        *,
        temporal_window: int = 3,
        feather_px: int = 2,
        model_name: str = "isnet-general-use",
        u2net_home: Optional[Path] = None,
    ) -> List[np.ndarray]:
        """Extract temporally smoothed, feathered foreground alpha masks via rembg.

        Raises:
            MissingDependencyError: If ``rembg`` is not installed or offline model weights
                are unavailable under ``U2NET_HOME``.
        """
        try:
            import rembg  # type: ignore[import-not-found]
        except ImportError as exc:
            raise MissingDependencyError(
                "rembg is required for subject cut-out overlays. "
                "Install with: pip install veas[segmentation]"
            ) from exc

        if u2net_home is not None:
            os.environ["U2NET_HOME"] = str(u2net_home)
        elif "U2NET_HOME" not in os.environ:
            os.environ["U2NET_HOME"] = str(Path.home() / ".u2net")

        try:
            session = rembg.new_session(model_name)
        except Exception as exc:
            raise MissingDependencyError(
                f"Failed to load rembg model '{model_name}' from U2NET_HOME="
                f"'{os.environ['U2NET_HOME']}'. In offline environments, pre-populate "
                f"the ONNX cache or install veas[segmentation]."
            ) from exc

        raw_masks: List[np.ndarray] = []
        for frame in frames:
            rgba = rembg.remove(frame, session=session)
            arr = np.asarray(rgba, dtype=np.float32)
            alpha = (
                arr[..., 3] / 255.0 if arr.ndim == 3 and arr.shape[2] >= 4 else arr[..., 0] / 255.0
            )
            raw_masks.append(np.clip(alpha, 0.0, 1.0))

        if not raw_masks:
            return []

        stack = np.stack(raw_masks, axis=0)
        # Temporal median smoothing over 3-5 frames
        win = max(3, min(5, temporal_window))
        half = win // 2
        smoothed: List[np.ndarray] = []
        for idx in range(len(raw_masks)):
            lo = max(0, idx - half)
            hi = min(len(raw_masks), idx + half + 1)
            med = np.median(stack[lo:hi], axis=0)
            if feather_px > 0:
                from scipy.ndimage import uniform_filter

                k = max(1, int(feather_px) * 2 + 1)
                med = uniform_filter(med, size=k)
            smoothed.append(np.clip(med, 0.0, 1.0))
        return smoothed

    @staticmethod
    def build_cutout_ride_in_filter(
        *,
        base_label: str,
        cutout_input_idx: int,
        out_label: str,
        start_sec: float = 0.70,
        end_sec: Optional[float] = 1.45,
        pad_prefix: str = "cut0",
    ) -> str:
        """Build FFmpeg filtergraph for horizontal ease-out cubic cut-out ride-in."""
        dur = max(0.1, (end_sec - start_sec) if end_sec is not None else 0.75)
        x_expr = f"-w+(w)*(1-pow(1-min(1,max(0,(t-{start_sec:.3f})/{dur:.3f})),3))"
        enable_expr = (
            f"enable='between(t,{start_sec:.3f},{end_sec:.3f})'"
            if end_sec is not None
            else f"enable='gte(t,{start_sec:.3f})'"
        )
        fg_pad = f"[{pad_prefix}_fg]"
        return (
            f"[{cutout_input_idx}:v]format=rgba,setpts=PTS-STARTPTS+{start_sec:.3f}/TB{fg_pad};"
            f"[{base_label.strip('[]')}]{fg_pad}overlay=x='{x_expr}':y=0:{enable_expr}:eof_action=pass"
            f"[{out_label.strip('[]')}]"
        )

    @staticmethod
    def build_bw_band_filter(
        *,
        base_label: str,
        out_label: str,
        start_sec: float = 11.25,
        end_sec: float = 12.45,
        band_height_ratio: float = 0.28,
        target_height: int = 1920,
        pad_prefix: str = "bw0",
    ) -> str:
        """Build FFmpeg filtergraph for a fixed-size horizontal B&W desaturated clip band (~1.2s)."""
        band_h = max(2, int(round(target_height * band_height_ratio)))
        if band_h % 2 != 0:
            band_h += 1
        y_off = max(0, (target_height - band_h) // 2)
        base_ref = f"[{base_label.strip('[]')}]"
        main_pad = f"[{pad_prefix}_main]"
        src_pad = f"[{pad_prefix}_src]"
        band_pad = f"[{pad_prefix}_band]"
        out_ref = f"[{out_label.strip('[]')}]"
        return (
            f"{base_ref}split=2{main_pad}{src_pad};"
            f"{src_pad}crop=iw:{band_h}:0:{y_off},hue=s=0{band_pad};"
            f"{main_pad}{band_pad}overlay=x=0:y={y_off}:enable='between(t,{start_sec:.3f},{end_sec:.3f})'{out_ref}"
        )
