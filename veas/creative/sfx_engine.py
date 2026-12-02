"""Procedural lavfi transition SFX synthesis and frame-exact audio alignment."""

from __future__ import annotations

from typing import List, Tuple

from veas.models.creative import TransitionDirective, TransitionSfxSpec


class SfxEngine:
    """Offline FFmpeg lavfi transition SFX synthesizer and alignment filter builder."""

    def build_lavfi_input_args(
        self,
        sfx: TransitionSfxSpec,
        *,
        sample_rate: int = 48000,
    ) -> List[str]:
        """Build offline FFmpeg `-f lavfi -i <expr>` input arguments for a procedural SFX preset."""
        if sfx.preset == "none":
            raise ValueError("Cannot build lavfi input args for sfx preset 'none'")

        dur = max(0.05, float(sfx.duration_sec))
        sr = int(sample_rate)

        if sfx.preset == "whoosh_soft":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=pink:r={sr},"
                f"bandpass=f=600:w=400,"
                f"volume='sin(PI*t/{dur:.3f})'"
            )
        elif sfx.preset == "whoosh_whip":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=white:r={sr},"
                f"bandpass=f='400+2600*sin(PI*t/{dur:.3f})':w=600,"
                f"volume='pow(sin(PI*t/{dur:.3f}),1.5)'"
            )
        elif sfx.preset == "riser":
            expr = (
                f"anoisesrc=d={dur:.3f}:c=pink:r={sr},"
                f"lowpass=f='200+3800*pow(t/{dur:.3f},2)',"
                f"volume='pow(t/{dur:.3f},2)'"
            )
        elif sfx.preset == "impact_sub":
            expr = (
                f"aevalsrc='sin(2*PI*(90-55*min(t/{dur:.3f},1))*t)*exp(-6*t)'"
                f":d={dur:.3f}:s={sr}"
            )
        elif sfx.preset == "flare_shimmer":
            expr = (
                f"aevalsrc='0.5*sin(2*PI*880*t)+0.35*sin(2*PI*1320*t)+0.15*sin(2*PI*1760*t)'"
                f":d={dur:.3f}:s={sr},"
                f"lowpass=f=2400,"
                f"volume='sin(PI*t/{dur:.3f})'"
            )
        else:
            raise ValueError(f"Unsupported transition SFX preset: '{sfx.preset}'")

        return ["-f", "lavfi", "-i", expr]

    def compute_alignment(
        self,
        directive: TransitionDirective,
        sfx: TransitionSfxSpec,
    ) -> Tuple[float, int]:
        """Compute (trim_start_sec, delay_ms) to align SFX peak to the transition midpoint.

        When `anchor_sec = midpoint - peak_offset_sec` is negative (near t=0),
        `delay_ms` is clamped to 0 and the head of the SFX is trimmed via `atrim=start=...`
        so the peak still lands at the exact transition midpoint.
        """
        midpoint_sec = directive.offset_sec + (directive.duration_sec * 0.5)
        anchor_sec = midpoint_sec - sfx.peak_offset_sec
        if anchor_sec < 0.0:
            return round(abs(anchor_sec), 4), 0
        return 0.0, int(round(anchor_sec * 1000.0))

    def build_sfx_filter_chain(
        self,
        directive: TransitionDirective,
        input_idx: int,
        out_label: str,
        *,
        sample_rate: int = 48000,
    ) -> str:
        """Build the per-transition audio normalization, gain, alignment, and padding chain."""
        sfx = directive.sfx
        if sfx is None or sfx.preset == "none":
            raise ValueError("TransitionDirective must have an active TransitionSfxSpec")

        trim_start_sec, delay_ms = self.compute_alignment(directive, sfx)
        stages: List[str] = []

        if trim_start_sec > 0.0:
            stages.append(
                f"atrim=start={trim_start_sec:.4f}:duration={sfx.duration_sec:.3f},asetpts=PTS-STARTPTS"
            )
        elif sfx.source_path is not None:
            stages.append(f"atrim=start=0:duration={sfx.duration_sec:.3f},asetpts=PTS-STARTPTS")

        stages.append(f"aformat=sample_rates={int(sample_rate)}:channel_layouts=stereo")
        stages.append(f"volume={sfx.gain_db:.1f}dB")
        stages.append(f"adelay={delay_ms}|{delay_ms}")
        stages.append("apad")

        return f"[{input_idx}:a]{','.join(stages)}[{out_label}]"
