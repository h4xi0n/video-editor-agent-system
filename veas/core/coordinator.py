"""Coordinator state machine, zero-token routing predicate evaluation, and crash recovery."""

from pathlib import Path
from typing import List

from veas.core.handoff_io import read_handoff, write_handoff
from veas.models.handoff import (
    ExecutionModeFlag,
    HandoffBrief,
    ModelClass,
    SpawnStatus,
)

TIER_SEQUENCE: List[str] = [
    "tier0",  # Coordinator routing
    "tier1",  # Creative Strategy (Director, Script)
    "tier2",  # Acoustic & Visual Intel (Ingest, Transcriber, SceneDetect)
    "tier3",  # Editorial Assembly (Editor, AudioSync)
    "tier4",  # Finishing & Aesthetics (Colorist, SoundEngineer, Motion)
    "tier5",  # Quality Control & Render (RenderExecutor, QCAuditor)
    "tier6",  # Governance & Delivery (MasterReviewer, Documenter, Publisher)
    "completed",
]


def evaluate_routing_predicates(handoff: HandoffBrief) -> str:
    """Evaluate zero-token boolean flags to deterministically select the specialist agent.

    Zero-Token Predicate Routing Architecture:
        In large-scale multi-agent workflows, invoking a frontier LLM solely to decide
        which specialist agent should handle a discrete post-production task is wasteful,
        slow, and susceptible to non-deterministic routing drift.

        Zero-token routing inspects structured boolean flags in the handoff brief:
        - `slow_motion`: Routes directly to `veas-slowmo-master`.
        - `storyline_build`: Routes directly to `veas-storyteller`.
        - `transition_decide`: Routes directly to `veas-transition-decider` (mixed-cut editorial classifier).
        - `cinematic_transitions`: Routes directly to `veas-transitions` (xfade/acrossfade planner).
        - `cinematic_effects`: Routes directly to `veas-effects`.
        - `smart_crop`: Routes directly to `veas-crop-analyzer`.
        - `photo_integration`: Routes directly to `veas-photo-animator`.
        - `overlay_enabled`: Routes directly to `veas-overlay`.
        - `production_master`: Routes directly to `veas-production-master`.
        - `analyze_reference`: Routes directly to `veas-ingest` (reference analysis pipeline).
        - `audio_sync`: Routes directly to `veas-audiosync` (FFT acoustic alignment).
        - `color_grade`: Routes directly to `veas-colorist` (LUT3D and grading).
        - `creative_grade`: Routes directly to `veas-colorist` (reference histogram matching).
        - `sidechain_ducking`: Routes directly to `veas-soundengineer` (compressor ducking).
        - `kinetic_subtitles`: Routes directly to `veas-motion` (burn-in styling).
        - `run_qc`: Routes directly to `veas-qc-auditor` (Quality Control Quartet).
        - `vertical_reframe`: Routes directly to `veas-publisher` (9:16 re-framing).

        If no specialized flag is enabled, falls back to `handoff.target_agent`.
    """
    if handoff.scriptwrite:
        return "veas-script"
    if handoff.slow_motion:
        return "veas-slowmo-master"
    if handoff.storyline_build:
        return "veas-storyteller"
    if handoff.transition_decide:
        return "veas-transition-decider"
    if handoff.cinematic_transitions:
        return "veas-transitions"
    if handoff.cinematic_effects:
        return "veas-effects"
    if handoff.smart_crop:
        return "veas-crop-analyzer"
    if handoff.photo_integration:
        return "veas-photo-animator"
    if handoff.overlay_enabled:
        return "veas-overlay"
    if handoff.production_master:
        return "veas-production-master"
    if handoff.analyze_reference:
        return "veas-ingest"
    if handoff.audio_sync:
        return "veas-audiosync"
    if handoff.color_grade:
        return "veas-colorist"
    if handoff.creative_grade:
        return "veas-colorist"
    if handoff.sidechain_ducking:
        return "veas-soundengineer"
    if handoff.kinetic_subtitles:
        return "veas-motion"
    if handoff.run_qc:
        return "veas-qc-auditor"
    if handoff.vertical_reframe:
        return "veas-publisher"

    return handoff.target_agent


class CoordinatorStateMachine:
    """State machine governing the 6-tier VEAS post-production assembly line.

    The state machine transitions sequentially across six distinct tiers:
    - Tier 0: Coordinator routing & brief generation
    - Tier 1: Creative Strategy (Director, Script)
    - Tier 2: Acoustic & Visual Intelligence (Ingest, Transcriber, SceneDetect)
    - Tier 3: Editorial Assembly (Editor, AudioSync)
    - Tier 4: Finishing & Aesthetics (Colorist, SoundEngineer, Motion)
    - Tier 5: Quality Control & Render (RenderExecutor, QCAuditor Quartet)
    - Tier 6: Governance & Delivery (MasterReviewer, Documenter, Publisher)

    State is persisted to `.veas/handoffs/{task_id}.md` upon every transition, ensuring
    full crash recovery and stateful resumption across process restarts.
    """

    def __init__(
        self,
        task_id: str,
        workspace_root: Path,
        mode: ExecutionModeFlag = ExecutionModeFlag.FULL,
    ):
        self.task_id = task_id
        self.workspace_root = workspace_root
        self.mode = mode
        self.handoff_path = workspace_root / ".veas" / "handoffs" / f"{task_id}.md"

        # Initialize default brief
        self.handoff = HandoffBrief(
            task_id=task_id,
            mode=mode,
            tier="tier0",
            target_agent="veas-coordinator",
            spawn_status=SpawnStatus.SPAWNED,
            model_class=ModelClass.NORMAL,
            goal="Coordinate post-production assembly",
            deliverable="Finished broadcast video assets in dist/",
        )

    @classmethod
    def load_from_disk(cls, workspace_root: Path, task_id: str) -> "CoordinatorStateMachine":
        """Restore coordinator state machine from an existing handoff on disk for crash recovery."""
        handoff_path = workspace_root / ".veas" / "handoffs" / f"{task_id}.md"
        if not handoff_path.exists():
            raise FileNotFoundError(f"Handoff state file not found: {handoff_path}")

        brief = read_handoff(handoff_path)
        machine = cls(task_id=task_id, workspace_root=workspace_root, mode=brief.mode)
        machine.handoff = brief
        return machine

    def save(self) -> Path:
        """Persist current state machine handoff to disk."""
        return write_handoff(self.handoff, self.handoff_path)

    def transition_next_tier(self, target_agent: str, goal: str = "") -> str:
        """Transition the state machine to the next tier in the 6-tier SDLC."""
        curr_tier = self.handoff.tier
        try:
            curr_idx = TIER_SEQUENCE.index(curr_tier)
            next_tier = (
                TIER_SEQUENCE[curr_idx + 1] if curr_idx + 1 < len(TIER_SEQUENCE) else "completed"
            )
        except ValueError:
            next_tier = "tier1"

        self.handoff = HandoffBrief(
            task_id=self.task_id,
            mode=self.mode,
            tier=next_tier,
            target_agent=target_agent,
            spawn_status=SpawnStatus.SPAWNED,
            model_class=ModelClass.NORMAL,
            goal=goal or f"Execute {next_tier} tasks via {target_agent}",
            docs=self.handoff.docs,
            context=self.handoff.context,
            deliverable=self.handoff.deliverable,
            audio_sync=self.handoff.audio_sync,
            color_grade=self.handoff.color_grade,
            kinetic_subtitles=self.handoff.kinetic_subtitles,
            sidechain_ducking=self.handoff.sidechain_ducking,
            vertical_reframe=self.handoff.vertical_reframe,
            run_qc=self.handoff.run_qc,
            remediation=self.handoff.remediation,
            analyze_reference=self.handoff.analyze_reference,
            creative_grade=self.handoff.creative_grade,
            reference_video_path=self.handoff.reference_video_path,
            slow_motion=self.handoff.slow_motion,
            storyline_build=self.handoff.storyline_build,
            transition_decide=self.handoff.transition_decide,
            cinematic_transitions=self.handoff.cinematic_transitions,
            cinematic_effects=self.handoff.cinematic_effects,
            smart_crop=self.handoff.smart_crop,
            photo_integration=self.handoff.photo_integration,
            overlay_enabled=self.handoff.overlay_enabled,
            production_master=self.handoff.production_master,
            learn_trends=self.handoff.learn_trends,
            apply_trends=self.handoff.apply_trends,
            look01_reel=self.handoff.look01_reel,
            audio_query=self.handoff.audio_query,
        )
        self.save()
        return next_tier
