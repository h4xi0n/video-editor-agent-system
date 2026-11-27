"""Complex FFmpeg filtergraph compiler for stream-copy, frame-accurate concat, color grading, ducking, and subtitles."""

from pathlib import Path
from typing import List, Optional, Tuple

from veas.models.edl import ExecutionMode, TimelineEDL
from veas.utils.paths import sanitize_ffmpeg_filter_path, write_filter_script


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


def compile_timeline_filtergraph(
    edl: TimelineEDL,
    scratch_dir: Path,
) -> Tuple[List[str], Optional[Path]]:
    """Compile a TimelineEDL into FFmpeg command arguments.

    Compilation Architecture:
        1. Pure Stream Copy Optimization:
           If all segments specify STREAM_COPY and no aesthetic filters (color grade,
           sidechain ducking, or burned-in subtitles) are active:
           - Single-segment cuts use rapid fast-seek `-ss` / `-to` with `-c copy`.
           - Multi-segment cuts compile into an FFmpeg concat demuxer script with `-c copy`,
             achieving zero transcoding loss and near-instantaneous execution.
        2. Frame-Accurate Filtergraph Assembly:
           When aesthetic filters or custom segment speed factors are present, the compiler
           builds a complex multi-stage filtergraph:
           - Video: `trim`, `setpts`, and concatenation into `[vconcat]`.
           - Audio: `atrim`, `asetpts`, `atempo`, and concatenation into `[aconcat]`.
           - Color Grade: `eq` (contrast, brightness, saturation) and `lut3d` (3D LUT file).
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

    # 1. Determine if pure STREAM_COPY can be used
    is_pure_stream_copy = (
        all(
            s.execution_mode == ExecutionMode.STREAM_COPY
            and s.speed_factor == 1.0
            and s.slowmo_interpolation == "none"
            and s.audio_mode == "keep"
            for s in edl.segments
        )
        and edl.color_grade is None
        and edl.subtitles is None
        and (edl.audio_bed is None or not edl.audio_bed.ducking_enabled)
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
    input_files: List[Path] = []
    file_to_idx: dict[Path, int] = {}

    for seg in edl.segments:
        if seg.source_path not in file_to_idx:
            file_to_idx[seg.source_path] = len(input_files)
            input_files.append(seg.source_path)

    music_idx: Optional[int] = None
    if edl.audio_bed:
        if edl.audio_bed.source_path not in file_to_idx:
            music_idx = len(input_files)
            file_to_idx[edl.audio_bed.source_path] = music_idx
            input_files.append(edl.audio_bed.source_path)
        else:
            music_idx = file_to_idx[edl.audio_bed.source_path]

    filter_chains: List[str] = []

    # Segment trim and concat filters
    for i, seg in enumerate(edl.segments):
        in_idx = file_to_idx[seg.source_path]
        v_label = f"v{i}"
        a_label = f"a{i}"

        v_parts = [f"[{in_idx}:v]trim=start={seg.in_point_sec:.3f}:end={seg.out_point_sec:.3f}"]
        if seg.slowmo_interpolation == "minterpolate":
            v_parts.append(
                f"minterpolate=fps={edl.target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
            )
        if seg.speed_factor == 1.0:
            v_parts.append("setpts=PTS-STARTPTS")
        else:
            v_pts = 1.0 / seg.speed_factor
            v_parts.append(f"setpts={v_pts:.4f}*(PTS-STARTPTS)")
        v_trim = ",".join(v_parts) + f"[{v_label}]"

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

        filter_chains.append(v_trim)
        filter_chains.append(a_trim)

    # Concat chain
    n_segs = len(edl.segments)
    concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(n_segs))
    filter_chains.append(f"{concat_inputs}concat=n={n_segs}:v=1:a=1[vconcat][aconcat]")

    curr_v = "[vconcat]"

    # Color grading
    if edl.color_grade:
        cg = edl.color_grade
        color_filters: List[str] = []
        if cg.contrast != 1.0 or cg.brightness != 0.0 or cg.saturation != 1.0:
            color_filters.append(
                f"eq=contrast={cg.contrast:.2f}:brightness={cg.brightness:.2f}:saturation={cg.saturation:.2f}"
            )
        if cg.lut_path:
            escaped_lut = sanitize_ffmpeg_filter_path(cg.lut_path)
            color_filters.append(f"lut3d=file={escaped_lut}")

        if color_filters:
            combined_cg = ",".join(color_filters)
            filter_chains.append(f"{curr_v}{combined_cg}[vcolor]")
            curr_v = "[vcolor]"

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
        filter_chains.append(f"{curr_v}subtitles={escaped_sub}:force_style='{style}'[vsub]")
        curr_v = "[vsub]"

    # Audio bed & Sidechain ducking
    curr_a = "[aconcat]"
    if edl.audio_bed:
        bed = edl.audio_bed
        filter_chains.append(f"[{music_idx}:a]volume={bed.base_volume_db:.1f}dB[m_att]")

        if bed.ducking_enabled:
            filter_chains.append(
                f"[m_att][aconcat]sidechaincompress="
                f"threshold=0.125:ratio=4:attack={bed.ducking_attack_ms}:release={bed.ducking_release_ms}:makeup=1[m_duck]"
            )
            filter_chains.append(
                "[aconcat][m_duck]amix=inputs=2:duration=first:dropout_transition=2[a_mix]"
            )
            filter_chains.append("[a_mix]loudnorm=I=-14.0:TP=-1.0[a_out]")
            curr_a = "[a_out]"
        else:
            filter_chains.append(
                "[aconcat][m_att]amix=inputs=2:duration=first:dropout_transition=2[a_mix]"
            )
            filter_chains.append("[a_mix]loudnorm=I=-14.0:TP=-1.0[a_out]")
            curr_a = "[a_out]"

    filter_complex_str = ";\n".join(filter_chains)

    # Build input args
    cmd: List[str] = []
    for f in input_files:
        cmd.extend(["-i", str(f)])

    # Check command length threshold (4,000 chars) for offloading to script
    script_path: Optional[Path] = None
    if len(filter_complex_str) > 4000:
        script_path = write_filter_script(filter_complex_str, scratch_dir)
        cmd.extend(["-filter_complex_script", str(script_path)])
    else:
        cmd.extend(["-filter_complex", filter_complex_str])

    # Map output streams
    cmd.extend(
        [
            "-map",
            curr_v,
            "-map",
            curr_a,
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
        ]
    )

    return cmd, script_path


def compile_vertical_reframe(
    input_path: Path,
    output_path: Path,
    target_width: int = 1080,
    target_height: int = 1920,
) -> List[str]:
    """Compile an FFmpeg command to crop and scale 16:9 media into 9:16 vertical video.

    Optical Geometry:
        To reframe a 16:9 horizontal frame (iw x ih) into 9:16 vertical orientation:
        - Crop Width: cw = ih * 9 / 16 (matching full frame height)
        - Horizontal Center Offset: x = (iw - cw) / 2 = (iw - ih * 9 / 16) / 2
        - Vertical Offset: y = 0
        - Scaling: scaled to target dimensions (target_width x target_height, e.g. 1080x1920).
    """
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
