"""Tests for veas-script models, scriptwriter engine, and coordinator routing."""

from veas.core.coordinator import evaluate_routing_predicates
from veas.creative.scriptwriter import (
    align_takes_to_transcript,
    build_hook_triad,
    build_script,
    get_llm_prompt_and_schema,
    ingest_sources,
)
from veas.models.handoff import HandoffBrief
from veas.models.script import (
    BeatArcFormat,
    HookFormula,
    ReferenceSourceType,
)


def test_ingest_sources_classifies_media_and_urls():
    sources = ingest_sources(
        raw_videos=["/nonexistent/a_roll.mp4"],
        raw_audios=["/nonexistent/voiceover.wav"],
        references=[
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.instagram.com/reel/ABC123/",
            "/nonexistent/ref_clip.mov",
            "/nonexistent/ref_track.mp3",
            "/nonexistent/notes.txt",
        ],
    )

    types = [s.source_type for s in sources]
    assert types == [
        ReferenceSourceType.RAW_VIDEO,
        ReferenceSourceType.RAW_AUDIO,
        ReferenceSourceType.YOUTUBE_URL,
        ReferenceSourceType.INSTAGRAM_URL,
        ReferenceSourceType.REFERENCE_VIDEO,
        ReferenceSourceType.REFERENCE_AUDIO,
        ReferenceSourceType.LOCAL_FILE,
    ]
    assert all(s.duration_sec is None for s in sources)


def test_build_hook_triad_all_five_formulas():
    sources = ingest_sources(["clip.mp4"], [], [])
    for formula in HookFormula:
        triad = build_hook_triad(formula, "color grading S-Log3", sources)
        assert triad.formula == formula
        assert triad.duration_sec == 3.0
        assert triad.visual
        assert triad.audio
        assert triad.on_screen_text


def test_build_script_short_form_4beat_and_fountain():
    script = build_script(
        title="S-Log3 in 30 Seconds",
        premise="grading Sony S-Log3 fast",
        arc_format=BeatArcFormat.SHORT_FORM_4BEAT,
        hook_formula=HookFormula.RESULT_FIRST,
        target_duration_sec=30.0,
    )
    assert len(script.beats) == 4
    assert script.beats[0].start_sec == 0.0
    assert script.beats[-1].end_sec == 30.0
    fountain = script.to_fountain()
    assert "Title: S-Log3 in 30 Seconds" in fountain
    assert ".HOOK TRIAD (RESULT_FIRST)" in fountain
    assert ".BEAT 1 - HOOK" in fountain
    assert script.fountain_text == fountain


def test_build_script_long_form_5act():
    script = build_script(
        title="Deep Dive",
        premise="building a multi-agent editor",
        arc_format=BeatArcFormat.LONG_FORM_5ACT,
        hook_formula=HookFormula.CONTRARIAN_FRAME,
        target_duration_sec=120.0,
    )
    assert len(script.beats) == 5
    assert script.beats[0].start_sec == 0.0
    assert script.beats[-1].end_sec == 120.0


def test_get_llm_prompt_and_schema():
    sources = ingest_sources([], [], ["https://youtu.be/xyz"])
    payload = get_llm_prompt_and_schema("AI video editing", BeatArcFormat.SHORT_FORM_4BEAT, sources)
    assert "system_prompt" in payload
    assert "user_prompt" in payload
    assert "json_schema" in payload
    assert "properties" in payload["json_schema"]


def test_align_takes_to_transcript():
    blocks = [
        "Most people miss this hidden detail about color grading",
        "Follow for part two",
    ]
    segments = [
        {"take_id": "take_1", "start": 0.0, "end": 3.2, "text": "Most people miss this detail about color grading"},
        {"take_id": "take_2", "start": 4.0, "end": 7.5, "text": "Most people miss this hidden detail about color grading"},
        {"take_id": "take_3", "start": 10.0, "end": 12.0, "text": "Follow for part two right now"},
    ]
    selections = align_takes_to_transcript(blocks, segments)
    assert len(selections) == 2
    assert selections[0].selected_take_id == "take_2"
    assert selections[0].outtake_ranges == [(0.0, 3.2)]
    assert selections[1].selected_take_id == "take_3"


def test_coordinator_routes_scriptwrite_to_veas_script():
    handoff = HandoffBrief(
        task_id="T-SCRIPT-01",
        target_agent="veas-director",
        goal="Write a 30s short-form script",
        deliverable="script.fountain",
        scriptwrite=True,
    )
    assert evaluate_routing_predicates(handoff) == "veas-script"
