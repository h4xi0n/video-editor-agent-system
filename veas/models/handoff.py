"""Domain models for agent handoffs and zero-token coordinator routing."""

from enum import Enum
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ExecutionModeFlag(str, Enum):
    """Pipeline orchestration mode."""

    FULL = "FULL"
    LITE = "LITE"


class SpawnStatus(str, Enum):
    """Lifecycle status of agent spawn in handoff state machine."""

    PENDING = "pending"
    SPAWNED = "spawned"
    COMPLETED = "completed"
    FAILED = "failed"


class ModelClass(str, Enum):
    """Execution model tier assigned to agent."""

    THINKING = "thinking"
    NORMAL = "normal"
    FAST = "fast"


class HandoffBrief(BaseModel):
    """Structured handoff brief governing agent transitions and predicate routing.

    Encapsulates task metadata, active tier status, model execution tier, deliverables,
    and zero-token routing flags that allow deterministic, token-free coordinator dispatch.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    mode: ExecutionModeFlag = ExecutionModeFlag.FULL
    tier: str = "none"
    target_agent: str
    spawn_status: SpawnStatus = SpawnStatus.SPAWNED
    model_class: ModelClass = ModelClass.NORMAL
    brief_path: Optional[Path] = None
    goal: str
    docs: List[str] = Field(default_factory=list)
    context: List[str] = Field(default_factory=list)
    deliverable: str
    next_agent: Optional[str] = None

    # Zero-token routing predicate flags
    audio_sync: bool = False
    color_grade: bool = False
    kinetic_subtitles: bool = False
    sidechain_ducking: bool = False
    vertical_reframe: bool = False
    run_qc: bool = False
    remediation: bool = False

    # Creative Intelligence routing predicate flags
    analyze_reference: bool = False
    creative_grade: bool = False
    reference_video_path: Optional[str] = None
    slow_motion: bool = False
    storyline_build: bool = False

    # VEAS-03 routing predicate flags
    cinematic_transitions: bool = False
    cinematic_effects: bool = False
    smart_crop: bool = False

    # VEAS-04 routing predicate flags
    transition_decide: bool = False
    photo_integration: bool = False
    overlay_enabled: bool = False
    production_master: bool = False

    # VEAS-05 Creative Trend & Style Memory flags
    learn_trends: bool = False
    apply_trends: bool = False

    # VEAS-06 Look 01 Reel preset flag
    look01_reel: bool = False

    # VEAS-07 Trending Audio Discovery
    audio_query: Optional[str] = None

    # VEAS-08 Screenwriter & Scriptwriter routing flag
    scriptwrite: bool = False
