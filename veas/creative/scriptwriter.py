"""Screenwriter & Scriptwriter engine for veas-script (zero-LLM fallback + LLM schema)."""

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from veas.models.script import (
    BeatArcFormat,
    HookFormula,
    HookTriad,
    ReferenceSource,
    ReferenceSourceType,
    ScreenplayScript,
    ScriptBeat,
    TakeSelection,
)

_AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg", ".opus"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


def _probe_duration_sec(path_str: str) -> Optional[float]:
    """Probe local media file duration via ffprobe, returning None on any failure."""
    path = Path(path_str)
    if not path.is_file():
        return None
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        data = json.loads(proc.stdout)
        duration = data.get("format", {}).get("duration")
        return float(duration) if duration is not None else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _classify_reference(uri: str) -> ReferenceSourceType:
    """Classify a reference URI into YouTube, Instagram, or local media type."""
    lower = uri.lower().strip()
    if "youtube.com" in lower or "youtu.be" in lower:
        return ReferenceSourceType.YOUTUBE_URL
    if "instagram.com" in lower:
        return ReferenceSourceType.INSTAGRAM_URL
    ext = Path(lower).suffix
    if ext in _AUDIO_EXTENSIONS:
        return ReferenceSourceType.REFERENCE_AUDIO
    if ext in _VIDEO_EXTENSIONS:
        return ReferenceSourceType.REFERENCE_VIDEO
    return ReferenceSourceType.LOCAL_FILE


def ingest_sources(
    raw_videos: List[str],
    raw_audios: List[str],
    references: List[str],
) -> List[ReferenceSource]:
    """Ingest and classify raw media and reference URLs/files."""
    sources: List[ReferenceSource] = []

    for uri in raw_videos:
        sources.append(
            ReferenceSource(
                source_type=ReferenceSourceType.RAW_VIDEO,
                uri=uri,
                title=Path(uri).name,
                duration_sec=_probe_duration_sec(uri),
            )
        )

    for uri in raw_audios:
        sources.append(
            ReferenceSource(
                source_type=ReferenceSourceType.RAW_AUDIO,
                uri=uri,
                title=Path(uri).name,
                duration_sec=_probe_duration_sec(uri),
            )
        )

    for uri in references:
        src_type = _classify_reference(uri)
        is_url = src_type in {
            ReferenceSourceType.YOUTUBE_URL,
            ReferenceSourceType.INSTAGRAM_URL,
        }
        sources.append(
            ReferenceSource(
                source_type=src_type,
                uri=uri,
                title=uri if is_url else Path(uri).name,
                duration_sec=None if is_url else _probe_duration_sec(uri),
            )
        )

    return sources


def build_hook_triad(
    formula: HookFormula,
    premise: str,
    sources: List[ReferenceSource],
) -> HookTriad:
    """Build a deterministic 0-3s HookTriad for any of the 5 hook formulas."""
    lead_source = sources[0].title or sources[0].uri if sources else "primary footage"

    templates: Dict[HookFormula, Tuple[str, str, str]] = {
        HookFormula.CURIOSITY_GAP: (
            f"Tight push-in on {lead_source} with subtle speed-ramp.",
            f"Most people miss this hidden detail about {premise} — watch closely.",
            "WAIT FOR IT...",
        ),
        HookFormula.CONTRARIAN_FRAME: (
            f"Split-screen contrast or abrupt freeze-frame on {lead_source}.",
            f"Everything you've been told about {premise} is backwards.",
            "UNPOPULAR TRUTH",
        ),
        HookFormula.RESULT_FIRST: (
            f"High-impact final payoff shot from {lead_source} in first 1.5s.",
            f"Here is the exact result of {premise} before we break down how it works.",
            "THE FINAL RESULT",
        ),
        HookFormula.PROBLEM_AGITATION: (
            f"Handheld close-up showing friction/pain point in {lead_source}.",
            f"Still struggling with {premise}? This is why it keeps failing.",
            "STOP DOING THIS",
        ),
        HookFormula.VISUAL_PATTERN_INTERRUPT: (
            f"Whip-pan or sudden scale/color shift into {lead_source}.",
            f"Stop scrolling — {premise} changes in the next three seconds.",
            "LOOK AT THIS",
        ),
    }

    visual, audio, on_screen_text = templates[formula]
    return HookTriad(
        formula=formula,
        duration_sec=3.0,
        visual=visual,
        audio=audio,
        on_screen_text=on_screen_text,
    )


def build_script(
    title: str,
    premise: str,
    arc_format: BeatArcFormat = BeatArcFormat.SHORT_FORM_4BEAT,
    hook_formula: HookFormula = HookFormula.CURIOSITY_GAP,
    sources: Optional[List[ReferenceSource]] = None,
    target_duration_sec: float = 30.0,
) -> ScreenplayScript:
    """Zero-LLM deterministic screenplay generator with time-boxed beats and Fountain output."""
    resolved_sources = sources or []
    hook_triad = build_hook_triad(hook_formula, premise, resolved_sources)

    if arc_format == BeatArcFormat.SHORT_FORM_4BEAT:
        beat_specs = [
            ("Hook", 0.10, "Open on 0-3s retention lock.", hook_triad.audio, hook_triad.on_screen_text),
            ("Setup", 0.25, "Establish context with clean A-roll.", f"Here is the setup behind {premise}.", "THE SETUP"),
            ("Escalation", 0.40, "Cut to dynamic B-roll and tighter pacing.", f"As {premise} unfolds, the key shift happens right here.", "KEY SHIFT"),
            ("Payoff & CTA", 0.25, "Deliver resolution and clear call-to-action.", f"That is how {premise} pays off. Follow for part two.", "FOLLOW FOR MORE"),
        ]
    else:
        beat_specs = [
            ("Act I: Hook & Inciting Premise", 0.12, "Establish stakes immediately.", hook_triad.audio, hook_triad.on_screen_text),
            ("Act II: Context & Rising Stakes", 0.23, "Introduce background and constraints.", f"To understand {premise}, we need to look at what's at stake.", "THE CONTEXT"),
            ("Act III: Midpoint Turn", 0.25, "Reveal core insight or turning point.", f"Here is the turning point that changes {premise}.", "TURNING POINT"),
            ("Act IV: Climax & Proof", 0.25, "Show peak evidence or transformation.", f"Watch the full proof of {premise} come together.", "THE PROOF"),
            ("Act V: Resolution & CTA", 0.15, "Synthesize takeaway and next step.", f"Take this framework for {premise} and apply it today.", "TAKEAWAY"),
        ]

    beats: List[ScriptBeat] = []
    cursor = 0.0
    for idx, (name, weight, visual, dialogue, ost) in enumerate(beat_specs, start=1):
        duration = round(target_duration_sec * weight, 2)
        end_sec = round(target_duration_sec if idx == len(beat_specs) else cursor + duration, 2)
        beats.append(
            ScriptBeat(
                beat_number=idx,
                name=name,
                start_sec=round(cursor, 2),
                end_sec=max(end_sec, round(cursor + 0.5, 2)),
                visual_direction=visual,
                audio_dialogue=dialogue,
                on_screen_text=ost,
                b_roll_cue=f"Cutaway supporting {name.lower()}" if idx > 1 else None,
                pacing_note="Fast cut" if arc_format == BeatArcFormat.SHORT_FORM_4BEAT else "Measured",
            )
        )
        cursor = end_sec

    script = ScreenplayScript(
        title=title,
        premise=premise,
        arc_format=arc_format,
        target_duration_sec=target_duration_sec,
        hook_triad=hook_triad,
        beats=beats,
        sources=resolved_sources,
    )
    script.fountain_text = script.to_fountain()
    return script


def get_llm_prompt_and_schema(
    premise: str,
    arc_format: BeatArcFormat,
    sources: List[ReferenceSource],
) -> Dict[str, Any]:
    """Return structured LLM prompt and JSON schema for ScreenplayScript."""
    source_summary = ", ".join(f"{s.source_type.value}:{s.uri}" for s in sources) or "none"
    return {
        "system_prompt": (
            "You are veas-script, an expert video screenwriter. "
            "Generate a tight, retention-optimized screenplay with a 0-3s HookTriad "
            "and time-boxed ScriptBeats conforming strictly to the provided JSON schema."
        ),
        "user_prompt": (
            f"Premise: {premise}\n"
            f"Arc Format: {arc_format.value}\n"
            f"Sources: {source_summary}"
        ),
        "json_schema": ScreenplayScript.model_json_schema(),
    }


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def align_takes_to_transcript(
    script_blocks: List[str],
    transcript_segments: List[Dict[str, Any]],
) -> List[TakeSelection]:
    """Align written script blocks to spoken transcript segments and tag outtakes."""
    selections: List[TakeSelection] = []

    for idx, block in enumerate(script_blocks):
        block_tokens = _tokenize(block)
        scored: List[Tuple[float, int, Dict[str, Any]]] = []

        for seg_idx, seg in enumerate(transcript_segments):
            seg_tokens = _tokenize(str(seg.get("text", "")))
            union = block_tokens | seg_tokens
            score = (len(block_tokens & seg_tokens) / len(union)) if union else 0.0
            scored.append((score, seg_idx, seg))

        if not scored:
            selections.append(
                TakeSelection(
                    script_block_index=idx,
                    script_text=block,
                    selected_take_id="unmatched",
                    start_sec=0.0,
                    end_sec=0.0,
                    confidence=0.0,
                )
            )
            continue

        scored.sort(key=lambda item: item[0], reverse=True)
        best_score, best_seg_idx, best_seg = scored[0]
        start_sec = float(best_seg.get("start_sec", best_seg.get("start", 0.0)))
        end_sec = float(best_seg.get("end_sec", best_seg.get("end", start_sec)))
        take_id = str(best_seg.get("take_id", f"take_{best_seg_idx + 1}"))

        outtakes: List[Tuple[float, float]] = []
        for alt_score, _, alt_seg in scored[1:]:
            if alt_score >= 0.25:
                alt_start = float(alt_seg.get("start_sec", alt_seg.get("start", 0.0)))
                alt_end = float(alt_seg.get("end_sec", alt_seg.get("end", alt_start)))
                outtakes.append((alt_start, alt_end))

        selections.append(
            TakeSelection(
                script_block_index=idx,
                script_text=block,
                selected_take_id=take_id,
                start_sec=start_sec,
                end_sec=end_sec,
                confidence=round(best_score, 4),
                outtake_ranges=outtakes,
            )
        )

    return selections
