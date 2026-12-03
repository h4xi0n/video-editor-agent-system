"""Handoff brief reader, parser, and writer for zero-token coordinator routing."""

import re
from pathlib import Path
from typing import List

from veas.models.handoff import (
    ExecutionModeFlag,
    HandoffBrief,
    ModelClass,
    SpawnStatus,
)


def read_handoff(file_path: Path) -> HandoffBrief:
    """Parse a .veas/handoffs/{TASK_ID}.md file into a strongly-typed HandoffBrief.

    Parser Design:
        Complies with MAS handoff protocols, extracting header key-values (TASK_ID,
        MODE, TIER, TARGET_AGENT, SPAWN_STATUS, MODEL_CLASS, AUDIO_QUERY),
        asterisk/hyphen-delimited bulleted lists (DOCS, CONTEXT), and zero-token boolean
        flags (AUDIO_SYNC, COLOR_GRADE, SIDECHAIN_DUCK, SUBTITLES, VERTICAL_REFRAME,
        RUN_QC, REMEDIATION, TRANSITION_DECIDE, CINEMATIC_TRANSITIONS,
        CINEMATIC_EFFECTS, SMART_CROP, PHOTO_INTEGRATION, OVERLAY_ENABLED,
        PRODUCTION_MASTER, LEARN_TRENDS, APPLY_TRENDS).
    """
    text = file_path.read_text(encoding="utf-8")

    def get_val(key: str, default: str = "") -> str:
        # Match "KEY: value" case-insensitively
        m = re.search(rf"^{key}\s*:\s*(.*)$", text, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else default

    def get_bool(key: str) -> bool:
        v = get_val(key, "no").lower()
        return v in ("yes", "y", "true", "1")

    # Parse multi-line list blocks (DOCS and CONTEXT)
    def get_list(section_name: str) -> List[str]:
        items: List[str] = []
        pattern = rf"^{section_name}\s*:\s*\n((?:(?:\*|-)\s+.*\n?)*)"
        m = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
        if m:
            block = m.group(1)
            for line in block.splitlines():
                line = line.strip()
                if line.startswith(("*", "-")):
                    item = line.lstrip("*-").strip()
                    if item:
                        items.append(item)
        return items

    task_id = get_val("TASK_ID", file_path.stem)
    mode_str = get_val("MODE", "FULL").upper()
    mode = ExecutionModeFlag.LITE if mode_str == "LITE" else ExecutionModeFlag.FULL

    tier = get_val("TIER", "none")
    target_agent = get_val("TARGET_AGENT", "veas-coordinator")

    spawn_str = get_val("SPAWN_STATUS", "spawned").lower()
    try:
        spawn_status = SpawnStatus(spawn_str)
    except ValueError:
        spawn_status = SpawnStatus.SPAWNED

    model_str = get_val("MODEL_CLASS", "normal").lower()
    try:
        model_class = ModelClass(model_str)
    except ValueError:
        model_class = ModelClass.NORMAL

    brief_path_str = get_val("BRIEF_PATH")
    brief_path = Path(brief_path_str) if brief_path_str else None

    goal = get_val("GOAL", "")
    docs = get_list("DOCS")
    context = get_list("CONTEXT")
    deliverable = get_val("DELIVERABLE", "")

    next_agent_str = get_val("NEXT_AGENT")
    next_agent = next_agent_str if next_agent_str else None

    # Zero-token routing flags
    audio_sync = get_bool("AUDIO_SYNC") or get_bool("SYNC")
    color_grade = get_bool("COLOR_GRADE") or get_bool("LUT")
    kinetic_subtitles = get_bool("SUBTITLES") or get_bool("SUBS")
    sidechain_ducking = get_bool("SIDECHAIN_DUCK") or get_bool("DUCK")
    vertical_reframe = get_bool("VERTICAL_REFRAME") or get_bool("VERT")
    run_qc = get_bool("RUN_QC") or get_bool("QC")
    remediation = get_bool("REMEDIATION") or get_bool("REM")
    transition_decide = get_bool("TRANSITION_DECIDE")
    cinematic_transitions = get_bool("CINEMATIC_TRANSITIONS") or get_bool("TRANSITIONS")
    cinematic_effects = get_bool("CINEMATIC_EFFECTS") or get_bool("EFFECTS")
    smart_crop = get_bool("SMART_CROP") or get_bool("CROP")
    photo_integration = (
        get_bool("PHOTO_INTEGRATION") or get_bool("PHOTO_ANIMATE") or get_bool("PHOTO")
    )
    overlay_enabled = (
        get_bool("OVERLAY_ENABLED") or get_bool("OVERLAY_APPLY") or get_bool("OVERLAY")
    )
    production_master = get_bool("PRODUCTION_MASTER") or get_bool("MASTER")
    learn_trends = get_bool("LEARN_TRENDS")
    apply_trends = get_bool("APPLY_TRENDS")
    audio_query_str = get_val("AUDIO_QUERY")
    audio_query = audio_query_str if audio_query_str else None

    return HandoffBrief(
        task_id=task_id,
        mode=mode,
        tier=tier,
        target_agent=target_agent,
        spawn_status=spawn_status,
        model_class=model_class,
        brief_path=brief_path,
        goal=goal,
        docs=docs,
        context=context,
        deliverable=deliverable,
        next_agent=next_agent,
        audio_sync=audio_sync,
        color_grade=color_grade,
        kinetic_subtitles=kinetic_subtitles,
        sidechain_ducking=sidechain_ducking,
        vertical_reframe=vertical_reframe,
        run_qc=run_qc,
        remediation=remediation,
        transition_decide=transition_decide,
        cinematic_transitions=cinematic_transitions,
        cinematic_effects=cinematic_effects,
        smart_crop=smart_crop,
        photo_integration=photo_integration,
        overlay_enabled=overlay_enabled,
        production_master=production_master,
        learn_trends=learn_trends,
        apply_trends=apply_trends,
        audio_query=audio_query,
    )


def write_handoff(brief: HandoffBrief, file_path: Path) -> Path:
    """Write a HandoffBrief to a .veas/handoffs/{TASK_ID}.md file in MAS format.

    Serializes the structured brief with standardized header fields, bulleted context lists,
    explicit zero-token predicate flags, and terminal DONE sentinel for cross-agent compatibility.
    """
    file_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"TASK_ID: {brief.task_id}",
        f"MODE: {brief.mode.value}",
        f"TIER: {brief.tier}",
        f"TARGET_AGENT: {brief.target_agent}",
        f"SPAWN_STATUS: {brief.spawn_status.value}",
        f"MODEL_CLASS: {brief.model_class.value}",
    ]

    if brief.brief_path:
        lines.append(f"BRIEF_PATH: {brief.brief_path}")

    lines.append(f"GOAL: {brief.goal}")

    lines.append("DOCS:")
    if brief.docs:
        for d in brief.docs:
            lines.append(f"* {d}")
    else:
        lines.append("* None")

    lines.append("CONTEXT:")
    if brief.context:
        for c in brief.context:
            lines.append(f"* {c}")
    else:
        lines.append("* None")

    lines.append(f"DELIVERABLE: {brief.deliverable}")

    if brief.next_agent:
        lines.append(f"NEXT_AGENT: {brief.next_agent}")

    # Write zero-token predicate flags
    if brief.audio_sync:
        lines.append("AUDIO_SYNC: yes")
    if brief.color_grade:
        lines.append("COLOR_GRADE: yes")
    if brief.sidechain_ducking:
        lines.append("SIDECHAIN_DUCK: yes")
    if brief.kinetic_subtitles:
        lines.append("SUBTITLES: yes")
    if brief.vertical_reframe:
        lines.append("VERTICAL_REFRAME: yes")
    if brief.run_qc:
        lines.append("RUN_QC: yes")
    if brief.remediation:
        lines.append("REMEDIATION: yes")
    if brief.transition_decide:
        lines.append("TRANSITION_DECIDE: yes")
    if brief.cinematic_transitions:
        lines.append("CINEMATIC_TRANSITIONS: yes")
    if brief.cinematic_effects:
        lines.append("CINEMATIC_EFFECTS: yes")
    if brief.smart_crop:
        lines.append("SMART_CROP: yes")
    if brief.photo_integration:
        lines.append("PHOTO_INTEGRATION: yes")
    if brief.overlay_enabled:
        lines.append("OVERLAY_ENABLED: yes")
    if brief.production_master:
        lines.append("PRODUCTION_MASTER: yes")
    if brief.learn_trends:
        lines.append("LEARN_TRENDS: yes")
    if brief.apply_trends:
        lines.append("APPLY_TRENDS: yes")
    if brief.audio_query:
        lines.append(f"AUDIO_QUERY: {brief.audio_query}")

    lines.append("DONE")

    content = "\n".join(lines) + "\n"
    file_path.write_text(content, encoding="utf-8")
    return file_path
