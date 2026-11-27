"""Utility functions to construct enriched Director agent prompts from creative profiles."""

from __future__ import annotations

from typing import Dict, List

from veas.models.creative import CreativeStyleProfile, PacingMap
from veas.models.treatment import CreativeTreatment

# ---------------------------------------------------------------------------
# Filmmaking knowledge bases (injected into Director prompts)
# ---------------------------------------------------------------------------

SHOT_TYPE_SEQUENCES: Dict[str, List[str]] = {
    "fast-paced": ["wide", "medium", "close-up", "insert", "cutaway"],
    "documentary": ["establishing", "wide", "medium", "detail", "cutaway"],
    "music-video": ["wide", "close-up", "extreme-close-up", "insert", "medium"],
    "cinematic": ["establishing", "wide", "medium", "close-up", "detail"],
    "hero-reveal": ["establishing", "medium", "close-up", "extreme-close-up", "wide"],
    "product-demo": ["establishing", "detail", "close-up", "medium", "insert"],
    "corporate": ["establishing", "wide", "medium", "close-up", "cutaway"],
    "event-recap": ["wide", "medium", "close-up", "cutaway", "detail"],
}

EMOTIONAL_ARC_PROMPTS: Dict[str, str] = {
    "hero": (
        "Open with quiet introspection — sparse coverage, minimal movement. "
        "Build urgency through accelerating cut frequency and rising handheld energy. "
        "Peak with kinetic, beat-locked montage. Resolve in a wide, contemplative hold."
    ),
    "journey": (
        "Establish world with expansive wide shots as the journey begins and characters evolve. "
        "Incrementally tighten coverage as protagonist commitment progresses. "
        "Climax in intimate close-up. Finish on horizon-gazing wide shot signifying transformation."
    ),
    "reveal": (
        "Conceal the subject through fragmented close-ups and abstract angles. "
        "Withhold context. Release in a single wide reveal shot at emotional peak. "
        "Let silence precede the reveal."
    ),
    "celebration": (
        "Lead with energy from frame one — dynamic movement, vivid colour. "
        "Sustain high-frequency cuts throughout. Use slow-motion for single peak moment "
        "then snap back to fast-cut celebration."
    ),
    "tension": (
        "Long-hold medium shots, sparse cutting. Let discomfort accumulate. "
        "Sudden burst of rapid close-cuts at peak tension. Resolve slowly."
    ),
    "inspirational": (
        "Open with grounded human detail to build hope and motivation. "
        "Escalate with uplifting wide movement and rising tempo toward a triumphant climax."
    ),
    "tension-release": (
        "Build tension methodically through tight framing and restrained cutting. "
        "Drive toward an unmistakable climax, then resolve with spacious, calm wide shots."
    ),
    "comedic": (
        "Keep the tone light and playful with crisp comedic timing, snappy reaction inserts, "
        "and unexpected cutaways that heighten humor."
    ),
}

CINEMATOGRAPHIC_PRINCIPLES: List[str] = [
    "Rule of thirds: place key subjects at grid intersections for compositional balance.",
    "Leading lines: use environmental geometry to draw the eye toward the subject.",
    "Motivated camera movement: every dolly, pan, or tilt must have narrative justification.",
    "Colour contrast: opposing colours in frame create inherent visual tension.",
    "Depth layering: foreground, midground, and background elements add dimensionality.",
    "180-degree rule: maintain consistent screen direction across all cuts in a sequence.",
    "Match cut: cut on action or visual similarity to maintain temporal flow.",
    "Beat-locked editing: align cuts to musical downbeats for perceived energy alignment.",
    "Negative space: deliberate emptiness communicates isolation, scale, or anticipation.",
    "Rack focus: shift focus plane mid-shot to redirect viewer attention.",
]


# ---------------------------------------------------------------------------
# Prompt-building utilities
# ---------------------------------------------------------------------------


def build_director_prompt(
    treatment: CreativeTreatment,
    style_profile: CreativeStyleProfile,
) -> str:
    """Build a detailed cinematographic direction prompt for the Director agent."""
    arc_key = treatment.emotional_arc.lower().strip()
    arc_guidance = EMOTIONAL_ARC_PROMPTS.get(
        arc_key,
        f"Shape the emotional arc around: {treatment.emotional_arc}.",
    )
    rhythm_block = build_shot_rhythm_instruction(style_profile.pacing_map)
    principles_block = "\n".join(f"- {p}" for p in CINEMATOGRAPHIC_PRINCIPLES)

    return (
        f"# Director Creative Brief — {treatment.task_id}: {treatment.title}\n\n"
        f"## Visual Tone & Color Palette\n"
        f"- Mood: {style_profile.color_grade.mood}\n"
        f"- LUT: {style_profile.color_grade.lut_name} "
        f"(contrast={style_profile.color_grade.contrast_scale:.2f}, "
        f"saturation={style_profile.color_grade.saturation_scale:.2f})\n"
        f"- Subtitle Animation: {style_profile.subtitle_style.animation} "
        f"({style_profile.subtitle_style.color_hex})\n"
        f"- Director Notes: {style_profile.director_notes}\n\n"
        f"## Emotional Arc Direction ({treatment.emotional_arc})\n"
        f"{arc_guidance}\n\n"
        f"{rhythm_block}\n\n"
        f"## Cinematographic Principles & Composition\n"
        f"Apply depth of field, rack focus, and balanced frame composition:\n"
        f"{principles_block}\n"
    )


def build_shot_rhythm_instruction(pacing_map: PacingMap) -> str:
    """Build a concise shot-rhythm instruction block from a PacingMap."""
    total_cuts = sum(len(seg.cut_points) for seg in pacing_map.segments)
    beat_status = "beat-aligned" if pacing_map.beat_aligned else "uniform"
    lines = [
        "## Shot Rhythm & Pacing Schedule",
        f"- Total Duration: {pacing_map.total_duration_sec:.2f} sec",
        f"- Segments: {len(pacing_map.segments)} | Total Cut Points: {total_cuts}",
        f"- Alignment: {beat_status} @ {pacing_map.bpm:.1f} BPM",
    ]
    for idx, seg in enumerate(pacing_map.segments, start=1):
        lines.append(
            f"  - Segment {idx} ({seg.start_sec:.2f}s–{seg.end_sec:.2f}s): "
            f"pattern={seg.rhythm_pattern}, energy={seg.energy_level:.2f}, "
            f"cuts={len(seg.cut_points)}"
        )
    return "\n".join(lines)
