"""Pydantic v2 models for VEAS Screenwriter & Scriptwriter (veas-script)."""

from enum import Enum
from typing import List, Optional, Tuple

from pydantic import BaseModel, Field


class ReferenceSourceType(str, Enum):
    """Supported input source types for script generation and take alignment."""

    RAW_VIDEO = "raw_video"
    RAW_AUDIO = "raw_audio"
    REFERENCE_VIDEO = "reference_video"
    REFERENCE_AUDIO = "reference_audio"
    YOUTUBE_URL = "youtube_url"
    INSTAGRAM_URL = "instagram_url"
    LOCAL_FILE = "local_file"


class ReferenceSource(BaseModel):
    """Normalized media or URL reference ingested by veas-script."""

    source_type: ReferenceSourceType
    uri: str
    title: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, ge=0.0)
    notes: Optional[str] = None


class HookFormula(str, Enum):
    """Five proven 0-3s retention hook formulas."""

    CURIOSITY_GAP = "curiosity_gap"
    CONTRARIAN_FRAME = "contrarian_frame"
    RESULT_FIRST = "result_first"
    PROBLEM_AGITATION = "problem_agitation"
    VISUAL_PATTERN_INTERRUPT = "visual_pattern_interrupt"


class HookTriad(BaseModel):
    """0-3s retention lock combining visual, audio, and on-screen text."""

    formula: HookFormula
    duration_sec: float = Field(default=3.0, ge=0.5, le=10.0)
    visual: str
    audio: str
    on_screen_text: str


class BeatArcFormat(str, Enum):
    """Narrative arc structure for short-form or long-form scripts."""

    SHORT_FORM_4BEAT = "short_form_4beat"
    LONG_FORM_5ACT = "long_form_5act"


class ScriptBeat(BaseModel):
    """A single time-boxed narrative beat in a screenplay."""

    beat_number: int = Field(ge=1)
    name: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    visual_direction: str
    audio_dialogue: str
    on_screen_text: Optional[str] = None
    b_roll_cue: Optional[str] = None
    pacing_note: Optional[str] = None


class TakeSelection(BaseModel):
    """Transcript-aligned take selection for a written script block."""

    script_block_index: int = Field(ge=0)
    script_text: str
    selected_take_id: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    outtake_ranges: List[Tuple[float, float]] = Field(default_factory=list)
    notes: Optional[str] = None


class ScreenplayScript(BaseModel):
    """Complete pre-production screenplay with hook triad, beats, and Fountain export."""

    title: str
    premise: str
    arc_format: BeatArcFormat
    target_duration_sec: float = Field(gt=0.0)
    hook_triad: HookTriad
    beats: List[ScriptBeat] = Field(default_factory=list)
    sources: List[ReferenceSource] = Field(default_factory=list)
    take_selections: List[TakeSelection] = Field(default_factory=list)
    fountain_text: str = ""

    def to_fountain(self) -> str:
        """Render the screenplay in standard Fountain plain-text format."""
        lines: List[str] = [
            f"Title: {self.title}",
            f"Notes: Premise: {self.premise} | Arc: {self.arc_format.value} | Target: {self.target_duration_sec:.1f}s",
            "",
            f".HOOK TRIAD ({self.hook_triad.formula.value.upper()}) [0.0s - {self.hook_triad.duration_sec:.1f}s]",
            "",
            f"[VISUAL] {self.hook_triad.visual}",
            "",
            f"> ON-SCREEN TEXT: {self.hook_triad.on_screen_text}",
            "",
            "NARRATOR (V.O.)",
            self.hook_triad.audio,
            "",
        ]

        for beat in self.beats:
            lines.append(
                f".BEAT {beat.beat_number} - {beat.name.upper()} [{beat.start_sec:.1f}s - {beat.end_sec:.1f}s]"
            )
            lines.append("")
            lines.append(beat.visual_direction)
            if beat.b_roll_cue:
                lines.append(f"[[B-ROLL: {beat.b_roll_cue}]]")
            if beat.on_screen_text:
                lines.append(f"> ON-SCREEN TEXT: {beat.on_screen_text}")
            lines.append("")
            lines.append("NARRATOR (V.O.)")
            lines.append(beat.audio_dialogue)
            if beat.pacing_note:
                lines.append(f"({beat.pacing_note})")
            lines.append("")

        return "\n".join(lines).strip() + "\n"
