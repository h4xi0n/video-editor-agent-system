"""Domain models for creative treatments and narrative structures."""

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PacingDirective(BaseModel):
    """Directives governing pacing, pause trimming, and cut frequency."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tempo: str = Field(description="fast, moderate, slow, dynamic")
    max_pause_duration_sec: float = Field(
        default=0.8, description="Silence threshold for cutting dead air"
    )
    target_cut_frequency_sec: float = Field(
        default=4.0, description="Average duration between cuts"
    )


class NarrativeSection(BaseModel):
    """Section of a narrative treatment mapped to source media."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    section_id: str
    title: str
    narrative_purpose: str
    target_duration_sec: float
    source_asset_id: str
    target_in_sec: Optional[float] = None
    target_out_sec: Optional[float] = None


class CreativeTreatment(BaseModel):
    """Creative strategy treatment defining pacing, emotional arc, and narrative structure."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    title: str
    target_duration_sec: float
    target_aspect_ratio: str = Field(default="16:9")
    emotional_arc: str
    pacing: PacingDirective
    sections: List[NarrativeSection] = Field(default_factory=list)
