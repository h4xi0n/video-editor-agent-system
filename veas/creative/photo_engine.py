"""Photo-to-Video Engine: Ken Burns zoompan motion, aspect-ratio framing, and beat alignment."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

from veas.models.creative import (
    SUPPORTED_PHOTO_EXTENSIONS,
    PhotoFramingMode,
    PhotoMotionPreset,
    PhotoMotionPresetName,
    PhotoPlan,
    PhotoSegmentDirective,
)

PHOTO_MOTION_PRESETS: Dict[PhotoMotionPresetName, PhotoMotionPreset] = {
    "zoom_in": PhotoMotionPreset(
        name="zoom_in",
        zoom_start=1.0,
        zoom_end=1.15,
        description="Gentle slow push-in toward frame center (1.00x -> 1.15x).",
    ),
    "zoom_out": PhotoMotionPreset(
        name="zoom_out",
        zoom_start=1.15,
        zoom_end=1.0,
        description="Gentle slow pull-back from 1.15x to full frame (1.00x).",
    ),
    "pan_left": PhotoMotionPreset(
        name="pan_left",
        zoom_start=1.12,
        zoom_end=1.12,
        description="Horizontal pan from right to left at 1.12x overscan.",
    ),
    "pan_right": PhotoMotionPreset(
        name="pan_right",
        zoom_start=1.12,
        zoom_end=1.12,
        description="Horizontal pan from left to right at 1.12x overscan.",
    ),
    "static_clean": PhotoMotionPreset(
        name="static_clean",
        zoom_start=1.0,
        zoom_end=1.0,
        description="Static framed still without zoompan motion for maximum render speed.",
    ),
}


class PhotoToVideoEngine:
    """Strict opt-in still-photo animation and aspect-ratio framing engine."""

    def get_preset(self, name: PhotoMotionPresetName) -> PhotoMotionPreset:
        """Return a curated photo motion preset by name."""
        if name not in PHOTO_MOTION_PRESETS:
            raise ValueError(
                f"Unknown photo motion preset '{name}'. Available: {list(PHOTO_MOTION_PRESETS)}"
            )
        return PHOTO_MOTION_PRESETS[name]

    @staticmethod
    def _snap_duration(
        default_duration_sec: float,
        *,
        cursor_sec: float,
        beat_times: Optional[Sequence[float]],
        bpm: Optional[float],
        min_duration_sec: float,
        max_duration_sec: float,
    ) -> Tuple[float, bool]:
        """Snap segment duration to beat grid or BPM interval within [min, max]."""
        if beat_times is not None and len(beat_times) >= 2:
            sorted_beats = sorted(float(b) for b in beat_times)
            target_end = cursor_sec + default_duration_sec
            valid_ends = [
                b
                for b in sorted_beats
                if min_duration_sec <= (b - cursor_sec) <= max_duration_sec
            ]
            if valid_ends:
                best_end = min(valid_ends, key=lambda b: abs(b - target_end))
                return round(best_end - cursor_sec, 4), True
            # Fallback to median inter-beat interval multiple
            intervals = [
                sorted_beats[i + 1] - sorted_beats[i]
                for i in range(len(sorted_beats) - 1)
                if sorted_beats[i + 1] > sorted_beats[i]
            ]
            if intervals:
                beat_len = intervals[len(intervals) // 2]
                n_beats = max(1, round(default_duration_sec / beat_len))
                snapped = max(min_duration_sec, min(max_duration_sec, n_beats * beat_len))
                return round(snapped, 4), True

        if bpm is not None and bpm > 0.0:
            beat_len = 60.0 / bpm
            n_beats = max(1, round(default_duration_sec / beat_len))
            snapped = max(min_duration_sec, min(max_duration_sec, n_beats * beat_len))
            return round(snapped, 4), True

        clamped = max(min_duration_sec, min(max_duration_sec, default_duration_sec))
        return round(clamped, 4), False

    def plan_photos(
        self,
        photo_paths: Sequence[Union[str, Path]],
        *,
        enabled: bool = False,
        motion_preset: PhotoMotionPresetName = "zoom_in",
        framing_mode: PhotoFramingMode = "blur_pillarbox",
        default_duration_sec: float = 4.0,
        min_duration_sec: float = 1.5,
        max_duration_sec: float = 8.0,
        beat_times: Optional[Sequence[float]] = None,
        bpm: Optional[float] = None,
        target_width: int = 1920,
        target_height: int = 1080,
        target_fps: float = 30.0,
        task_id: str = "VEAS-04",
    ) -> PhotoPlan:
        """Build an opt-in PhotoPlan from still image paths.

        When `enabled=False` or `photo_paths` is empty, returns a zero-directive no-op
        `PhotoPlan(enabled=False)` that preserves `ExecutionMode.STREAM_COPY`.
        """
        if not enabled or not photo_paths:
            return PhotoPlan(
                task_id=task_id,
                enabled=False,
                directives=[],
                total_duration_sec=0.0,
            )

        self.get_preset(motion_preset)
        if target_width <= 0 or target_height <= 0 or target_width % 2 != 0 or target_height % 2 != 0:
            raise ValueError(
                f"target_width ({target_width}) and target_height ({target_height}) must be positive even integers"
            )
        if target_fps <= 0.0:
            raise ValueError(f"target_fps ({target_fps}) must be > 0")

        directives: List[PhotoSegmentDirective] = []
        cursor = 0.0
        for idx, raw_path in enumerate(photo_paths):
            p = Path(raw_path)
            if p.suffix.lower() not in SUPPORTED_PHOTO_EXTENSIONS:
                raise ValueError(
                    f"Unsupported photo extension '{p.suffix}' for '{p}'. "
                    f"Supported: {sorted(SUPPORTED_PHOTO_EXTENSIONS)}"
                )
            dur, snapped = self._snap_duration(
                default_duration_sec,
                cursor_sec=cursor,
                beat_times=beat_times,
                bpm=bpm,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
            )
            directives.append(
                PhotoSegmentDirective(
                    segment_id=f"photo_{idx:02d}",
                    source_path=str(p),
                    duration_sec=dur,
                    motion_preset=motion_preset,
                    framing_mode=framing_mode,
                    target_width=target_width,
                    target_height=target_height,
                    target_fps=target_fps,
                    beat_snapped=snapped,
                )
            )
            cursor += dur

        return PhotoPlan(
            task_id=task_id,
            enabled=True,
            directives=directives,
            total_duration_sec=round(cursor, 4),
        )

    def build_photo_input_args(self, directive: PhotoSegmentDirective) -> List[str]:
        """Build FFmpeg looped input arguments for a still-photo directive."""
        return [
            "-loop",
            "1",
            "-t",
            f"{directive.duration_sec:.3f}",
            "-i",
            str(directive.source_path),
        ]

    def build_photo_filter(
        self,
        directive: PhotoSegmentDirective,
        input_idx: int,
        out_v_label: str = "v0",
        out_a_label: Optional[str] = None,
        audio_sample_rate: int = 48000,
    ) -> str:
        """Compile FFmpeg framing, Ken Burns zoompan motion, and optional silent audio."""
        w = directive.target_width
        h = directive.target_height
        fps = directive.target_fps
        n_frames = max(1, round(directive.duration_sec * fps))
        framed_label = f"framed_{input_idx}"

        if directive.framing_mode == "blur_pillarbox":
            framing_chain = (
                f"[{input_idx}:v]split=2[bg_{input_idx}][fg_{input_idx}];"
                f"[bg_{input_idx}]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},boxblur=20:5,eq=brightness=-0.08[bg_blur_{input_idx}];"
                f"[fg_{input_idx}]scale={w}:{h}:force_original_aspect_ratio=decrease[fg_fit_{input_idx}];"
                f"[bg_blur_{input_idx}][fg_fit_{input_idx}]overlay=(W-w)/2:(H-h)/2,setsar=1[{framed_label}]"
            )
        else:
            framing_chain = (
                f"[{input_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},setsar=1[{framed_label}]"
            )

        motion = directive.motion_preset
        if motion == "static_clean":
            motion_chain = (
                f"[{framed_label}]fps={fps},setsar=1,format=yuv420p,settb=AVTB[{out_v_label}]"
            )
        else:
            upscale = f"scale={w * 2}:-1:flags=lanczos"
            if motion == "zoom_in":
                zp = (
                    f"zoompan=z='min(zoom+0.0015,1.15)':"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={n_frames}:fps={fps}:s={w}x{h}"
                )
            elif motion == "zoom_out":
                zp = (
                    f"zoompan=z='if(eq(on,0),1.15,max(1.0,zoom-0.0015))':"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={n_frames}:fps={fps}:s={w}x{h}"
                )
            elif motion == "pan_left":
                zp = (
                    f"zoompan=z='1.12':"
                    f"x='(iw-iw/zoom)*(1-on/{n_frames})':y='ih/2-(ih/zoom/2)':"
                    f"d={n_frames}:fps={fps}:s={w}x{h}"
                )
            else:  # pan_right
                zp = (
                    f"zoompan=z='1.12':"
                    f"x='(iw-iw/zoom)*(on/{n_frames})':y='ih/2-(ih/zoom/2)':"
                    f"d={n_frames}:fps={fps}:s={w}x{h}"
                )
            motion_chain = (
                f"[{framed_label}]{upscale},{zp},setsar=1,format=yuv420p,settb=AVTB[{out_v_label}]"
            )

        parts = [framing_chain, motion_chain]
        if out_a_label is not None:
            parts.append(
                f"anullsrc=channel_layout=stereo:sample_rate={audio_sample_rate},"
                f"atrim=duration={directive.duration_sec:.3f},asetpts=PTS-STARTPTS[{out_a_label}]"
            )
        return ";".join(parts)
