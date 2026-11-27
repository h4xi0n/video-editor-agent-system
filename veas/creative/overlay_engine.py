"""Opt-in Overlay Engine: PiP, watermarks, timed lower-thirds, and blend-mode FX."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from veas.models.creative import (
    OverlayDirective,
    OverlayPlan,
    OverlayType,
)
from veas.utils.paths import sanitize_ffmpeg_filter_path

DEFAULT_Z_ORDER: Dict[OverlayType, int] = {
    "blend_fx": 0,
    "pip": 1,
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
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


class OverlayEngine:
    """Strict opt-in visual overlay compositing engine."""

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

        indexed = list(enumerate(directives))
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

        for idx, directive in enumerate(plan.directives):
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
