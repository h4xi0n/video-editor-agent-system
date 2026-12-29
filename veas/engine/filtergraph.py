"""Complex FFmpeg filtergraph compiler for stream-copy, frame-accurate concat, color grading, ducking, and subtitles."""

import logging
from pathlib import Path
from typing import List, Literal, Optional, Tuple

from veas.creative.effects_engine import EffectsEngine
from veas.creative.overlay_engine import OverlayEngine
from veas.creative.photo_engine import PhotoToVideoEngine
from veas.creative.sfx_engine import SfxEngine
from veas.creative.transitions_engine import TransitionsEngine
from veas.models.creative import CropAnalysisResult
from veas.models.edl import ColorGradeSpec, ExecutionMode, TimelineEDL, VideoSegment
from veas.utils.hardware import build_hdr_to_sdr_filter
from veas.utils.paths import sanitize_ffmpeg_filter_path, write_filter_script

logger = logging.getLogger(__name__)

LOOK01_LUTS_DIR = Path(__file__).resolve().parent.parent / "creative" / "luts"
_SLOG3_ALIASES = {"slog3", "s-log3", "s-log3/s-gamut3.cine", "sgamut3cine"}


def check_slog3_profile(
    color_transfer: Optional[str] = None,
    source_log_profile: Optional[str] = None,
) -> Optional[str]:
    """Warn when Look 01 S-Log3 LUT is paired with non-S-Log3 footage.

    Returns the warning message if a non-S-Log3 profile is detected, else None.
    """
    profile = (source_log_profile or color_transfer or "").strip().lower()
    if not profile or profile in _SLOG3_ALIASES:
        return None
    msg = (
        f"Look 01 LUT expects Sony S-Log3 / S-Gamut3.Cine input, but detected "
        f"'{source_log_profile or color_transfer}'. Colors may shift; never substitute "
        "generic eq filters as Look 01."
    )
    logger.warning(msg)
    return msg


def build_look01_color_grade_spec(
    lut_variant: Literal["65", "33"] = "65",
    lut_path: Optional[Path] = None,
    source_log_profile: Optional[str] = "slog3",
) -> ColorGradeSpec:
    """Build a ColorGradeSpec configured for Look 01 16-bit tetrahedral S-Log3 grading."""
    resolved_lut = lut_path or (
        LOOK01_LUTS_DIR / f"Look01_TealOrange_Master_SLog3_{lut_variant}.cube"
    )
    return ColorGradeSpec(
        lut_path=resolved_lut,
        lut_interp="tetrahedral",
        lut_bit_depth="rgb48le",
        input_color_range="tv",
        input_color_matrix="bt709",
        vignette_angle="PI/8",
        grain_c0s=4,
        source_log_profile=source_log_profile,
    )


def build_atempo_chain(speed_factor: float) -> str:
    """Build a valid chained FFmpeg atempo filter string for any speed_factor in [0.25, 4.0].

    FFmpeg's atempo filter requires each stage to be within [0.5, 2.0].
    """
    if speed_factor == 1.0:
        return ""
    stages: List[str] = []
    remaining = float(speed_factor)
    while remaining < 0.5 - 1e-6:
        stages.append("atempo=0.50")
        remaining /= 0.5
    while remaining > 2.0 + 1e-6:
        stages.append("atempo=2.00")
        remaining /= 2.0
    stages.append(f"atempo={remaining:.2f}")
    return ",".join(stages)


def build_cubic_kinetic_zoom_filter(
    width: int,
    height: int,
    n_frames: int,
    mode: Literal["opener_pull_out", "ease_out_in", "ease_out_out"],
) -> str:
    """Build cubic ease-out kinetic zoom scale+crop FFmpeg filter expression."""
    if n_frames <= 0:
        raise ValueError(f"n_frames must be positive, got {n_frames}")
    if mode == "opener_pull_out":
        expr = f"1.14-0.12*(1-pow(1-n/{n_frames},3))"
    elif mode == "ease_out_in":
        expr = f"1.00+0.12*(1-pow(1-n/{n_frames},3))"
    elif mode == "ease_out_out":
        expr = f"1.12-0.10*(1-pow(1-n/{n_frames},3))"
    else:
        raise ValueError(f"Unsupported kinetic zoom mode: {mode!r}")
    return (
        f"scale=w='trunc({width}*({expr})/2)*2':"
        f"h='trunc({height}*({expr})/2)*2':eval=frame,"
        f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2"
    )


def build_segment_render_command(
    seg: VideoSegment,
    out_path: Path,
    *,
    width: int,
    height: int,
    fps: float,
    crf: int = 12,
    preset: str = "fast",
    has_zscale: Optional[bool] = None,
) -> List[str]:
    """Build deterministic standalone FFmpeg command to render a single VideoSegment."""
    chain: List[str] = []
    if seg.transpose is not None:
        chain.append(f"transpose={int(seg.transpose)}")
    if seg.is_hdr:
        chain.append(build_hdr_to_sdr_filter(has_zscale=has_zscale))
    if seg.slowmo_interpolation == "minterpolate":
        chain.append(
            f"minterpolate=fps={fps:g}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        )
    if seg.speed_factor != 1.0:
        v_pts = 1.0 / seg.speed_factor
        chain.append(f"setpts={v_pts:.4f}*PTS,fps={fps:g}")
    else:
        chain.append(f"fps={fps:g}")

    chain.append(
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2"
    )

    if seg.kinetic_zoom not in (None, "none"):
        n_frames = seg.target_frames or max(
            1, int(round(((seg.out_point_sec - seg.in_point_sec) / seg.speed_factor) * fps))
        )
        assert seg.kinetic_zoom is not None and seg.kinetic_zoom != "none"
        chain.append(build_cubic_kinetic_zoom_filter(width, height, n_frames, seg.kinetic_zoom))

    if seg.color_filter and seg.color_filter.strip():
        chain.append(seg.color_filter.strip())

    chain.append("setsar=1,format=yuv420p")

    cmd: List[str] = ["-y", "-loglevel", "error"]
    if seg.disable_autorotate or seg.transpose is not None:
        cmd.extend(["-display_rotation:v:0", "0"])
    cmd.extend(
        [
            "-ss",
            f"{seg.in_point_sec:.3f}",
            "-i",
            str(seg.source_path),
            "-vf",
            ",".join(chain),
            "-r",
            f"{fps:g}",
            "-fps_mode",
            "cfr",
        ]
    )
    if seg.target_frames is not None:
        cmd.extend(["-frames:v", str(seg.target_frames)])
    else:
        dur_sec = (seg.out_point_sec - seg.in_point_sec) / seg.speed_factor
        cmd.extend(["-t", f"{dur_sec:.3f}"])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-crf",
            str(crf),
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out_path),
        ]
    )
    return cmd


def _apply_draft_to_cmd(cmd: List[str], preset: str, crf: int) -> List[str]:
    """Override -preset and -crf in an FFmpeg command list for draft/proxy renders."""
    updated = list(cmd)
    if "-preset" in updated:
        idx = updated.index("-preset")
        if idx + 1 < len(updated):
            updated[idx + 1] = preset
    elif "copy" not in updated:
        updated.extend(["-preset", preset])
    if "-crf" in updated:
        idx = updated.index("-crf")
        if idx + 1 < len(updated):
            updated[idx + 1] = str(crf)
    elif "copy" not in updated:
        updated.extend(["-crf", str(crf)])
    return updated


def compile_timeline_filtergraph(
    edl: TimelineEDL,
    scratch_dir: Path,
    *,
    auto_fallback_missing_filters: bool = False,
    draft: bool = False,
) -> Tuple[List[str], Optional[Path]]:
    """Compile a TimelineEDL into FFmpeg command arguments.

    Compilation Architecture:
        1. Pure Stream Copy Optimization:
           If all segments specify STREAM_COPY and no aesthetic filters (color grade,
           sidechain ducking, burned-in subtitles, visual effects, overlays, or
           non-`hard_cut` transitions) are active:
           - Single-segment cuts use rapid fast-seek `-ss` / `-to` with `-c copy`.
           - Multi-segment cuts compile into an FFmpeg concat demuxer script with `-c copy`,
             achieving zero transcoding loss and near-instantaneous execution.
        2. Frame-Accurate Filtergraph Assembly:
           When aesthetic filters or custom segment speed factors are present, the compiler
           builds a complex multi-stage filtergraph:
           - Video: `trim`, `setpts`, and concatenation into `[vconcat]` (plus mixed-cut
             `hard_cut`/`j_cut`/`l_cut` `concat`, `xfade`, and `flare_leak` screen-blend).
           - Audio: `atrim`, `asetpts`, `atempo`, and concatenation into `[aconcat]` (plus
             split-edit `acrossfade`+`apad`, transition `acrossfade`, and SFX `amix` bus).
           - Color Grade: `eq` (contrast, brightness, saturation), `lut3d`/`haldclut`
             (3D LUT / HaldCLUT PNG with `lut_interp`), and `split`+`blend` intensity mixing.
           - Subtitles: `subtitles` filter with SSA force_style styling parameters.
           - Audio Bed Ducking: `volume` attenuation, `sidechaincompress` dynamic ducking,
             `amix` summation, and `loudnorm` standard compliance filter.
        3. Script Offload:
           If the compiled filtergraph string exceeds 4,000 characters (approaching Windows
           cmd.exe 8,191-character and shell limit thresholds), the filtergraph is written to
           a UTF-8 .filter file and referenced via `-filter_complex_script`.

    Returns:
        (command_args, script_file_path_if_any)
    """
    scratch_dir.mkdir(parents=True, exist_ok=True)

    draft_active = draft or bool(edl.draft_profile and edl.draft_profile.enabled)
    draft_profile = edl.draft_profile
    if draft_active:
        from veas.models.edl import DraftProfile

        if draft_profile is None:
            draft_profile = DraftProfile(enabled=True)
        new_h = min(edl.target_height, draft_profile.max_height)
        if new_h != edl.target_height and edl.target_height > 0:
            scaled_w = int(round(edl.target_width * (new_h / float(edl.target_height))))
            new_w = max(2, scaled_w - (scaled_w % 2))
        else:
            new_w = edl.target_width
        new_fps = (
            min(edl.target_fps, draft_profile.max_fps)
            if draft_profile.max_fps is not None
            else edl.target_fps
        )
        edl = edl.model_copy(
            update={
                "target_width": new_w,
                "target_height": new_h,
                "target_fps": new_fps,
            }
        )

    has_transitions = bool(
        edl.transition_plan and edl.transition_plan.enabled and edl.transition_plan.directives
    )
    has_non_hard_cut_transitions = bool(
        has_transitions
        and edl.transition_plan
        and any(d.edit_type != "hard_cut" for d in edl.transition_plan.directives)
    )
    has_visual_effects = bool(
        edl.effects_plan and edl.effects_plan.enabled and edl.effects_plan.directives
    )
    has_photos = bool(edl.photo_plan and edl.photo_plan.enabled and edl.photo_plan.directives)
    has_overlays = bool(
        edl.overlay_plan and edl.overlay_plan.enabled and edl.overlay_plan.directives
    )
    has_master = bool(edl.production_master_plan and edl.production_master_plan.enabled)

    # 1. Determine if pure STREAM_COPY can be used
    is_pure_stream_copy = (
        all(
            s.execution_mode == ExecutionMode.STREAM_COPY
            and s.speed_factor == 1.0
            and s.slowmo_interpolation == "none"
            and s.audio_mode == "keep"
            and not s.is_hdr
            and s.color_filter is None
            and s.transpose is None
            and s.kinetic_zoom in (None, "none")
            and not s.disable_autorotate
            for s in edl.segments
        )
        and edl.color_grade is None
        and edl.subtitles is None
        and (edl.audio_bed is None or not edl.audio_bed.ducking_enabled)
        and edl.premixed_audio_path is None
        and not has_non_hard_cut_transitions
        and not has_visual_effects
        and not edl.crop_filter
        and not has_photos
        and not has_overlays
        and not has_master
    )

    if is_pure_stream_copy:
        if len(edl.segments) == 1:
            seg = edl.segments[0]
            cmd = [
                "-ss",
                f"{seg.in_point_sec:.3f}",
                "-to",
                f"{seg.out_point_sec:.3f}",
                "-i",
                str(seg.source_path),
                "-c",
                "copy",
            ]
            return cmd, None
        else:
            # Multi-segment stream-copy concat demuxer
            concat_list = scratch_dir / f"concat_{edl.task_id}.txt"
            lines = []
            for seg in edl.segments:
                sanitized = str(seg.source_path).replace("\\", "/")
                lines.append(f"file '{sanitized}'")
                lines.append(f"inpoint {seg.in_point_sec:.3f}")
                lines.append(f"outpoint {seg.out_point_sec:.3f}")
            concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

            cmd = [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
            ]
            return cmd, None

    # 2. Frame-accurate filtergraph compilation
    # Collect unique input files and assign input indices
    input_specs: List[List[str]] = []
    file_to_idx: dict[Path, int] = {}
    autorotate_disabled_paths = {
        seg.source_path
        for seg in edl.segments
        if seg.disable_autorotate or seg.transpose is not None
    }

    for seg in edl.segments:
        if seg.source_path not in file_to_idx:
            file_to_idx[seg.source_path] = len(input_specs)
            if seg.source_path in autorotate_disabled_paths:
                input_specs.append(["-display_rotation:v:0", "0", "-i", str(seg.source_path)])
            else:
                input_specs.append(["-i", str(seg.source_path)])

    use_premixed = edl.premixed_audio_path is not None
    premixed_idx: Optional[int] = None
    music_idx: Optional[int] = None
    if use_premixed and edl.premixed_audio_path is not None:
        premixed_idx = len(input_specs)
        input_specs.append(["-i", str(edl.premixed_audio_path)])
    elif edl.audio_bed:
        if edl.audio_bed.source_path not in file_to_idx:
            music_idx = len(input_specs)
            file_to_idx[edl.audio_bed.source_path] = music_idx
            input_specs.append(["-i", str(edl.audio_bed.source_path)])
        else:
            music_idx = file_to_idx[edl.audio_bed.source_path]

    filter_chains: List[str] = []
    effects_engine = EffectsEngine() if has_visual_effects else None
    transitions_engine = TransitionsEngine() if has_transitions else None
    photo_engine = PhotoToVideoEngine() if has_photos else None
    overlay_engine = (
        OverlayEngine(auto_pillow_fallback=auto_fallback_missing_filters)
        if has_overlays
        else None
    )

    # Segment trim and concat filters
    for i, seg in enumerate(edl.segments):
        in_idx = file_to_idx[seg.source_path]
        v_label = f"v{i}"
        a_label = f"a{i}"

        v_parts = [f"[{in_idx}:v]trim=start={seg.in_point_sec:.3f}:end={seg.out_point_sec:.3f}"]
        if seg.transpose is not None:
            v_parts.append(f"transpose={int(seg.transpose)}")
        if seg.is_hdr:
            v_parts.append(build_hdr_to_sdr_filter())
        if seg.slowmo_interpolation == "minterpolate":
            v_parts.append(
                f"minterpolate=fps={edl.target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
            )
        if seg.speed_factor == 1.0:
            v_parts.append("setpts=PTS-STARTPTS")
        else:
            v_pts = 1.0 / seg.speed_factor
            v_parts.append(f"setpts={v_pts:.4f}*(PTS-STARTPTS)")

        if edl.crop_filter:
            v_parts.append(edl.crop_filter)

        if effects_engine and edl.effects_plan:
            seg_dur = (seg.out_point_sec - seg.in_point_sec) / seg.speed_factor
            for d_idx, directive in enumerate(edl.effects_plan.directives):
                if edl.color_grade and edl.color_grade.uses_look01_chain:
                    if (
                        directive.preset == "vignette"
                        and edl.color_grade.vignette_angle is not None
                    ) or (
                        directive.preset == "film_grain" and edl.color_grade.grain_c0s is not None
                    ):
                        continue
                if directive.scope == "per_segment" and (
                    directive.segment_id is None or directive.segment_id == seg.segment_id
                ):
                    v_parts.append(
                        effects_engine.build_effect_filter(
                            directive,
                            width=edl.target_width,
                            height=edl.target_height,
                            fps=edl.target_fps,
                            duration_sec=seg_dur,
                            pad_prefix=f"fx_{i}_{d_idx}",
                        )
                    )

        if seg.kinetic_zoom not in (None, "none"):
            n_frames = seg.target_frames or max(
                1,
                int(round(((seg.out_point_sec - seg.in_point_sec) / seg.speed_factor) * edl.target_fps)),
            )
            assert seg.kinetic_zoom is not None and seg.kinetic_zoom != "none"
            v_parts.append(
                f"scale={edl.target_width}:{edl.target_height}:force_original_aspect_ratio=increase,"
                f"crop={edl.target_width}:{edl.target_height}:(iw-{edl.target_width})/2:(ih-{edl.target_height})/2"
            )
            v_parts.append(
                build_cubic_kinetic_zoom_filter(
                    edl.target_width, edl.target_height, n_frames, seg.kinetic_zoom
                )
            )

        if seg.color_filter and seg.color_filter.strip():
            v_parts.append(seg.color_filter.strip())

        if has_transitions:
            v_parts.append(
                f"fps={edl.target_fps},"
                f"scale={edl.target_width}:{edl.target_height}:force_original_aspect_ratio=decrease,"
                f"pad={edl.target_width}:{edl.target_height}:(ow-iw)/2:(oh-ih)/2,"
                f"setsar=1,format=yuv420p,settb=AVTB"
            )

        v_trim = ",".join(v_parts) + f"[{v_label}]"
        filter_chains.append(v_trim)

        if not use_premixed:
            a_parts = [
                f"[{in_idx}:a]atrim=start={seg.in_point_sec:.3f}:end={seg.out_point_sec:.3f}",
                "asetpts=PTS-STARTPTS",
            ]
            if seg.audio_mode == "mute":
                a_parts.append("afade=t=out:d=0.15,volume=0")
            elif seg.audio_mode == "ambient_dip":
                a_parts.append("volume=-12dB,lowpass=f=800")
                if seg.speed_factor != 1.0:
                    a_parts.append(build_atempo_chain(seg.speed_factor))
            elif seg.speed_factor != 1.0:
                a_parts.append(build_atempo_chain(seg.speed_factor))
            a_trim = ",".join(a_parts) + f"[{a_label}]"
            filter_chains.append(a_trim)

    # Photo segments (still-to-video zoompan + silent audio synthesis)
    n_photo_segs = 0
    if has_photos and photo_engine and edl.photo_plan:
        n_photo_segs = len(edl.photo_plan.directives)
        base_seg_count = len(edl.segments)
        for p_idx, p_dir in enumerate(edl.photo_plan.directives):
            p_in_idx = len(input_specs)
            input_specs.append(photo_engine.build_photo_input_args(p_dir))
            seg_idx = base_seg_count + p_idx
            filter_chains.append(
                photo_engine.build_photo_filter(
                    p_dir,
                    p_in_idx,
                    out_v_label=f"v{seg_idx}",
                    out_a_label=f"a{seg_idx}",
                    audio_sample_rate=edl.audio_sample_rate,
                )
            )
            if use_premixed:
                filter_chains.append(f"[a{seg_idx}]anullsink")

    # Concat or xfade/acrossfade transition chain
    n_segs = len(edl.segments) + n_photo_segs
    if has_transitions and transitions_engine and edl.transition_plan:
        directives = edl.transition_plan.directives
        if n_segs == 1 or not directives:
            filter_chains.append("[v0]null[vconcat]")
            if not use_premixed:
                filter_chains.append("[a0]anull[aconcat]")
        else:
            for idx, directive in enumerate(directives):
                v_left = "v0" if idx == 0 else f"vx{idx}"
                v_right = f"v{idx + 1}"
                v_out = "vconcat" if idx == len(directives) - 1 else f"vx{idx + 1}"

                a_left = "a0" if idx == 0 else f"ax{idx}"
                a_right = f"a{idx + 1}"
                a_out = "aconcat" if idx == len(directives) - 1 else f"ax{idx + 1}"

                if directive.edit_type == "hard_cut":
                    filter_chains.append(f"[{v_left}][{v_right}]concat=n=2:v=1:a=0[{v_out}]")
                    if not use_premixed:
                        filter_chains.append(f"[{a_left}][{a_right}]concat=n=2:v=0:a=1[{a_out}]")
                elif directive.edit_type in ("j_cut", "l_cut"):
                    split_dur = (
                        directive.audio_lead_sec
                        if directive.edit_type == "j_cut"
                        else directive.audio_linger_sec
                    )
                    filter_chains.append(f"[{v_left}][{v_right}]concat=n=2:v=1:a=0[{v_out}]")
                    if not use_premixed:
                        # Pad audio tail by split_dur so audio duration stays aligned with non-overlapped video concat
                        filter_chains.append(
                            f"[{a_left}][{a_right}]"
                            f"acrossfade=d={split_dur:.3f}:c1={directive.audio_curve}:c2={directive.audio_curve},"
                            f"apad=pad_dur={split_dur:.3f}[{a_out}]"
                        )
                else:
                    filter_chains.append(
                        transitions_engine.build_xfade_filter(directive, v_left, v_right, v_out)
                    )
                    if not use_premixed:
                        filter_chains.append(
                            transitions_engine.build_acrossfade_filter(
                                directive, a_left, a_right, a_out
                            )
                        )
    else:
        if use_premixed:
            concat_inputs = "".join(f"[v{i}]" for i in range(n_segs))
            filter_chains.append(f"{concat_inputs}concat=n={n_segs}:v=1:a=0[vconcat]")
        else:
            concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(n_segs))
            filter_chains.append(f"{concat_inputs}concat=n={n_segs}:v=1:a=1[vconcat][aconcat]")

    curr_v = "[vconcat]"

    # Post-xfade optical flare_leak transitions (strictly opt-in per directive.flare)
    if has_transitions and edl.transition_plan:
        flare_fx = effects_engine or EffectsEngine()
        for f_idx, directive in enumerate(edl.transition_plan.directives):
            if directive.edit_type != "transition" or directive.flare is None:
                continue
            start_t = directive.offset_sec
            end_t = directive.offset_sec + directive.duration_sec
            enable_expr = f"between(t,{start_t:.3f},{end_t:.3f})"
            opacity = 0.25 + 0.55 * directive.flare.intensity
            out_pad = f"[vflare_{f_idx}]"
            if directive.flare.asset_path is not None:
                flare_in_idx = len(input_specs)
                input_specs.append(["-i", str(directive.flare.asset_path)])
                filter_chains.append(
                    f"[{flare_in_idx}:v]setpts=PTS-STARTPTS+{start_t:.3f}/TB[fl_pts_{f_idx}];"
                    f"[fl_pts_{f_idx}]{curr_v}scale2ref[fl_sc_{f_idx}][fl_base_{f_idx}];"
                    f"[fl_base_{f_idx}][fl_sc_{f_idx}]"
                    f"blend=all_mode=screen:all_opacity={opacity:.2f}:enable='{enable_expr}'{out_pad}"
                )
            else:
                flare_chain = flare_fx.build_screen_blend_chain(
                    pad_prefix=f"fl_{f_idx}",
                    sigma=8.0 + 24.0 * directive.flare.intensity,
                    opacity=opacity,
                    luma_threshold=180,
                    warmth=directive.flare.warmth,
                    enable_expr=enable_expr,
                )
                filter_chains.append(f"{curr_v}{flare_chain}{out_pad}")
            curr_v = out_pad

    # Color grading
    if edl.color_grade:
        cg = edl.color_grade
        if cg.uses_look01_chain and cg.source_log_profile:
            check_slog3_profile(source_log_profile=cg.source_log_profile)

        color_filters: List[str] = []
        if cg.contrast != 1.0 or cg.brightness != 0.0 or cg.saturation != 1.0:
            color_filters.append(
                f"eq=contrast={cg.contrast:.2f}:brightness={cg.brightness:.2f}:saturation={cg.saturation:.2f}"
            )
        if cg.uses_look01_chain:
            if cg.input_color_range or cg.input_color_matrix:
                in_range = cg.input_color_range or "tv"
                in_matrix = cg.input_color_matrix or "bt709"
                color_filters.append(
                    f"scale=in_range={in_range}:in_color_matrix={in_matrix}:flags=lanczos"
                )
            if cg.lut_bit_depth == "rgb48le":
                color_filters.append("format=rgb48le")

        if cg.lut_path and cg.lut_intensity > 0.0:
            is_haldclut = cg.lut_path.suffix.lower() == ".png"
            if is_haldclut:
                hald_idx = len(input_specs)
                input_specs.append(["-i", str(cg.lut_path)])
                lut_filter = f"haldclut=interp={cg.lut_interp}"
            else:
                escaped_lut = sanitize_ffmpeg_filter_path(cg.lut_path)
                lut_filter = f"lut3d=file={escaped_lut}:interp={cg.lut_interp}"

            if cg.lut_intensity == 1.0 and not is_haldclut:
                color_filters.append(lut_filter)
            else:
                if color_filters:
                    filter_chains.append(f"{curr_v}{','.join(color_filters)}[vcolor_pre]")
                    curr_v = "[vcolor_pre]"
                    color_filters.clear()

                has_post_lut = bool(
                    cg.uses_look01_chain
                    and (
                        cg.lut_bit_depth == "rgb48le"
                        or cg.vignette_angle
                        or cg.grain_c0s is not None
                    )
                )
                lut_out_pad = "[vcolor_lut]" if has_post_lut else "[vcolor]"
                if cg.lut_intensity == 1.0 and is_haldclut:
                    filter_chains.append(f"{curr_v}[{hald_idx}:v]{lut_filter}{lut_out_pad}")
                else:
                    # Blend graded stream with original via split + normal-mode opacity
                    lut_in = f"[lut_src][{hald_idx}:v]" if is_haldclut else "[lut_src]"
                    filter_chains.append(
                        f"{curr_v}split[lut_base][lut_src];"
                        f"{lut_in}{lut_filter}[lut_graded];"
                        f"[lut_base][lut_graded]blend=all_mode=normal:all_opacity={cg.lut_intensity:.2f}"
                        f"{lut_out_pad}"
                    )
                curr_v = lut_out_pad

        if cg.uses_look01_chain:
            if cg.lut_bit_depth == "rgb48le":
                color_filters.append("format=rgb24")
            if cg.vignette_angle:
                color_filters.append(f"vignette={cg.vignette_angle}")
            if cg.lut_bit_depth == "rgb48le" or cg.grain_c0s is not None:
                color_filters.append("format=yuv420p")
            if cg.grain_c0s is not None:
                color_filters.append(f"noise=c0s={cg.grain_c0s}:c0f=t")

        if color_filters:
            combined_cg = ",".join(color_filters)
            filter_chains.append(f"{curr_v}{combined_cg}[vcolor]")
            curr_v = "[vcolor]"

    # Global post-color visual effects
    if effects_engine and edl.effects_plan:
        global_directives = [d for d in edl.effects_plan.directives if d.scope == "global"]
        for g_idx, directive in enumerate(global_directives):
            if edl.color_grade and edl.color_grade.uses_look01_chain:
                if (
                    directive.preset == "vignette" and edl.color_grade.vignette_angle is not None
                ) or (directive.preset == "film_grain" and edl.color_grade.grain_c0s is not None):
                    continue
            fx_str = effects_engine.build_effect_filter(
                directive,
                width=edl.target_width,
                height=edl.target_height,
                fps=edl.target_fps,
                pad_prefix=f"gfx{g_idx}",
            )
            out_pad = "[vfx]" if g_idx == len(global_directives) - 1 else f"[vfx_{g_idx}]"
            filter_chains.append(f"{curr_v}{fx_str}{out_pad}")
            curr_v = out_pad

    # Opt-in Overlay Engine (post-color/effects, pre-subtitles)
    if has_overlays and overlay_engine and edl.overlay_plan:
        ov_chains, ov_inputs, curr_v = overlay_engine.compile_overlay_plan(
            edl.overlay_plan,
            base_label=curr_v,
            start_input_idx=len(input_specs),
            target_width=edl.target_width,
            target_height=edl.target_height,
            target_fps=edl.target_fps,
        )
        filter_chains.extend(ov_chains)
        for ov_path, is_still in ov_inputs:
            if is_still:
                input_specs.append(["-loop", "1", "-i", str(ov_path)])
            else:
                input_specs.append(["-i", str(ov_path)])

    # Subtitles burn-in
    if edl.subtitles and edl.subtitles.burn_in:
        sub = edl.subtitles
        escaped_sub = sanitize_ffmpeg_filter_path(sub.transcript_path)
        style = (
            f"FontName={sub.font_name},"
            f"FontSize={sub.font_size},"
            f"PrimaryColour={sub.primary_color_hex},"
            f"OutlineColour={sub.outline_color_hex},"
            f"Outline={sub.outline_width},"
            f"Alignment={sub.alignment}"
        )
        sub_opts = [f"subtitles={escaped_sub}"]
        if sub.fonts_dir is not None:
            sub_opts.append(f"fontsdir={sanitize_ffmpeg_filter_path(sub.fonts_dir)}")
        sub_opts.append(f"force_style='{style}'")
        filter_chains.append(f"{curr_v}{':'.join(sub_opts)}[vsub]")
        curr_v = "[vsub]"

    # Production Master video finishing (BT.709 setparams + micro-sharpening)
    if has_master and edl.production_master_plan and edl.production_master_plan.video_filter_chain:
        filter_chains.append(f"{curr_v}{edl.production_master_plan.video_filter_chain}[vmaster]")
        curr_v = "[vmaster]"

    # Transition SFX bus (mixed onto [aconcat] with normalize=0 to preserve base audio gain)
    if use_premixed and premixed_idx is not None:
        curr_a = f"{premixed_idx}:a:0"
    else:
        curr_a = "[aconcat]"
        sfx_directives = (
            [
                d
                for d in edl.transition_plan.directives
                if d.edit_type == "transition" and d.sfx is not None and d.sfx.preset != "none"
            ]
            if has_transitions and edl.transition_plan
            else []
        )
        if sfx_directives:
            sfx_engine = SfxEngine()
            sfx_pads: List[str] = []
            for s_idx, directive in enumerate(sfx_directives):
                assert directive.sfx is not None
                sfx_in_idx = len(input_specs)
                if directive.sfx.source_path is not None:
                    input_specs.append(["-i", str(directive.sfx.source_path)])
                else:
                    input_specs.append(
                        sfx_engine.build_lavfi_input_args(
                            directive.sfx,
                            sample_rate=edl.audio_sample_rate,
                        )
                    )
                sfx_label = f"sfx_{s_idx}"
                filter_chains.append(
                    sfx_engine.build_sfx_filter_chain(
                        directive,
                        sfx_in_idx,
                        sfx_label,
                        sample_rate=edl.audio_sample_rate,
                    )
                )
                sfx_pads.append(sfx_label)

            mix_inputs = curr_a + "".join(f"[{p}]" for p in sfx_pads)
            filter_chains.append(
                f"{mix_inputs}amix=inputs={1 + len(sfx_pads)}:duration=first:dropout_transition=0:normalize=0[a_sfx_mix]"
            )
            curr_a = "[a_sfx_mix]"

        # Audio bed & Sidechain ducking
        if edl.audio_bed:
            bed = edl.audio_bed
            filter_chains.append(f"[{music_idx}:a]volume={bed.base_volume_db:.1f}dB[m_att]")

            if bed.ducking_enabled:
                filter_chains.append(
                    f"[m_att]{curr_a}sidechaincompress="
                    f"threshold=0.125:ratio=4:attack={bed.ducking_attack_ms}:release={bed.ducking_release_ms}:makeup=1[m_duck]"
                )
                filter_chains.append(
                    f"{curr_a}[m_duck]amix=inputs=2:duration=first:dropout_transition=2[a_mix]"
                )
            else:
                filter_chains.append(
                    f"{curr_a}[m_att]amix=inputs=2:duration=first:dropout_transition=2[a_mix]"
                )

            if (
                has_master
                and edl.production_master_plan
                and edl.production_master_plan.audio_filter_chain
            ):
                # Skip inline loudnorm so ProductionMaster applies unified loudnorm once
                curr_a = "[a_mix]"
            else:
                filter_chains.append("[a_mix]loudnorm=I=-14.0:TP=-1.0[a_out]")
                curr_a = "[a_out]"
        elif sfx_directives and not (
            has_master
            and edl.production_master_plan
            and edl.production_master_plan.audio_filter_chain
        ):
            filter_chains.append(f"{curr_a}loudnorm=I=-14.0:TP=-1.0[a_out]")
            curr_a = "[a_out]"

        # Production Master audio finishing (highpass + loudnorm + alimiter)
        if has_master and edl.production_master_plan and edl.production_master_plan.audio_filter_chain:
            filter_chains.append(f"{curr_a}{edl.production_master_plan.audio_filter_chain}[a_master]")
            curr_a = "[a_master]"

    filter_complex_str = ";\n".join(filter_chains)

    # Build input args
    cmd: List[str] = []
    for spec in input_specs:
        cmd.extend(spec)

    # Check command length threshold (4,000 chars) for offloading to script
    script_path: Optional[Path] = None
    if len(filter_complex_str) > 4000:
        script_path = write_filter_script(filter_complex_str, scratch_dir)
        cmd.extend(["-filter_complex_script", str(script_path)])
    else:
        cmd.extend(["-filter_complex", filter_complex_str])

    # Map output streams
    cmd.extend(["-map", curr_v, "-map", curr_a])

    if has_master and edl.production_master_plan and edl.production_master_plan.ffmpeg_encode_args:
        encode_args = edl.production_master_plan.ffmpeg_encode_args
        if "-color_primaries" not in encode_args:
            cmd.extend(
                [
                    "-color_primaries",
                    "bt709",
                    "-color_trc",
                    "bt709",
                    "-colorspace",
                    "bt709",
                ]
            )
        cmd.extend(encode_args)
    else:
        cmd.extend(
            [
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
            ]
        )

    if use_premixed and "-c:a" not in cmd:
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", str(edl.audio_sample_rate)])

    if draft_active and draft_profile is not None:
        cmd = _apply_draft_to_cmd(cmd, draft_profile.preset, draft_profile.crf)
    return cmd, script_path


def compile_vertical_reframe(
    input_path: Path,
    output_path: Path,
    target_width: int = 1080,
    target_height: int = 1920,
    crop_result: Optional[CropAnalysisResult] = None,
) -> List[str]:
    """Compile an FFmpeg command to crop and scale media into target vertical/custom dimensions.

    When `crop_result` is provided:
    - If `crop_result.crop_required` is True and `crop_result.ffmpeg_filter` is set, uses the
      focus-aware crop filter followed by `scale={target_width}:{target_height}`.
    - If `crop_result.crop_required` is False, skips cropping and emits only `scale=...`.
    - When `crop_result` is None, falls back to the classic 16:9 -> 9:16 center crop.
    """
    if crop_result is not None:
        if crop_result.crop_required and crop_result.ffmpeg_filter:
            filter_expr = f"{crop_result.ffmpeg_filter},scale={target_width}:{target_height}"
        else:
            filter_expr = f"scale={target_width}:{target_height}"
    else:
        filter_expr = f"crop=ih*9/16:ih:(iw-ih*9/16)/2:0,scale={target_width}:{target_height}"
    return [
        "-i",
        str(input_path),
        "-vf",
        filter_expr,
        "-c:a",
        "copy",
        str(output_path),
    ]


def build_contact_sheet_command(
    input_path: Path,
    output_path: Path,
    fps: float = 3.0,
    tile: str = "4x4",
    burn_timestamps: bool = True,
    font_path: Optional[Path] = None,
) -> List[str]:
    """Build FFmpeg args to generate a timestamped contact sheet (fps=3 pre-edit, fps=4 post-edit)."""
    vf_parts = [f"fps={fps:g}"]
    if burn_timestamps:
        drawtext_opts = [
            "text='%{pts\\:hms}'",
            "fontsize=24",
            "fontcolor=white",
            "box=1",
            "boxcolor=black@0.6",
            "x=10",
            "y=10",
        ]
        if font_path is not None:
            drawtext_opts.append(f"fontfile={sanitize_ffmpeg_filter_path(font_path)}")
        vf_parts.append("drawtext=" + ":".join(drawtext_opts))
    vf_parts.extend(["scale=360:-1", f"tile={tile}"])
    return [
        "-y",
        "-i",
        str(input_path),
        "-vf",
        ",".join(vf_parts),
        "-frames:v",
        "1",
        str(output_path),
    ]


def build_comparison_still_command(
    raw_path: Path,
    graded_path: Path,
    output_path: Path,
    timestamp_sec: float = 0.0,
) -> List[str]:
    """Build FFmpeg args to extract a side-by-side (raw left, graded right) comparison still."""
    return [
        "-y",
        "-ss",
        f"{timestamp_sec:.3f}",
        "-i",
        str(raw_path),
        "-ss",
        f"{timestamp_sec:.3f}",
        "-i",
        str(graded_path),
        "-filter_complex",
        "[0:v][1:v]hstack=inputs=2[cmp]",
        "-map",
        "[cmp]",
        "-frames:v",
        "1",
        str(output_path),
    ]
