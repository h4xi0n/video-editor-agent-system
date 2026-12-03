"""Unit tests for Storyline models and StorylineEngine."""

from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from veas.creative.storyline_engine import StorylineEngine
from veas.models.creative import (
    ClipProfile,
    DominantPalette,
    MotionProfile,
    MusicStructure,
    MusicZone,
    SlowMotionCandidate,
    StoryBeat,
    StorylinePlan,
)

pytestmark = pytest.mark.unit


def _palette(l_val: float = 60.0, sat: float = 0.5) -> DominantPalette:
    return DominantPalette(
        hex_colors=["#AA5533"],
        lab_centroids=[[l_val, 20.0, 15.0]],
        saturation_mean=sat,
        brightness_mean=0.6,
    )


def test_storyline_models_frozen_and_validation():
    zone = MusicZone(
        zone_type="drop",
        start_sec=10.0,
        end_sec=20.0,
        mean_energy=0.85,
        peak_energy=1.0,
    )
    music = MusicStructure(
        source_path="track.mp3",
        duration_sec=30.0,
        bpm=128.0,
        beat_times=[0.0, 0.5, 1.0],
        energy_envelope=[0.2, 0.9, 0.3],
        zones=[zone],
        drop_timestamp_sec=12.0,
    )
    beat = StoryBeat(
        act="climax",
        source_path="clip_01.mp4",
        in_sec=1.0,
        out_sec=4.0,
        timeline_start_sec=12.0,
        timeline_end_sec=18.0,
        speed_factor=0.5,
        use_minterpolate=False,
        beat_aligned=True,
        narrative_role="hero_slowmo",
    )
    plan = StorylinePlan(
        task_id="STORY-1",
        theme="cinematic",
        music=music,
        beats=[beat],
        total_duration_sec=18.0,
        act_summary={"climax": 1},
    )
    assert StorylinePlan.model_validate_json(plan.model_dump_json()) == plan

    with pytest.raises(ValidationError):
        plan.theme = "fast"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        MusicStructure(
            source_path="track.mp3",
            duration_sec=30.0,
            bpm=128.0,
            beat_times=[2.0, 1.0],
            zones=[zone],
            drop_timestamp_sec=12.0,
        )
    with pytest.raises(ValidationError):
        StoryBeat(
            act="climax",
            source_path="c.mp4",
            in_sec=5.0,
            out_sec=2.0,
            timeline_start_sec=0.0,
            timeline_end_sec=2.0,
            narrative_role="hero",
        )


def test_analyze_music_fallback_without_librosa(monkeypatch, tmp_path):
    monkeypatch.setattr("veas.creative.storyline_engine.librosa", None)
    track = tmp_path / "song.mp3"
    track.write_bytes(b"")

    engine = StorylineEngine()
    music = engine.analyze_music(track)
    assert music.bpm > 0
    assert len(music.beat_times) > 5
    assert music.beat_times == sorted(music.beat_times)
    zone_types = [z.zone_type for z in music.zones]
    assert "intro" in zone_types
    assert "drop" in zone_types
    assert "outro" in zone_types


def test_build_storyline_five_acts_and_diversity(monkeypatch, tmp_path):
    clips = [tmp_path / f"clip_{i:02d}.mp4" for i in range(1, 5)]
    for c in clips:
        c.write_bytes(b"")
    track = tmp_path / "music.mp3"
    track.write_bytes(b"")

    profiles = [
        ClipProfile(
            source_path=str(clips[0]),
            duration_sec=8.0,
            fps=120.0,
            width=1920,
            height=1080,
            motion=MotionProfile(mean_magnitude=10.0, peak_magnitude=25.0, motion_class="dynamic"),
            palette=_palette(20.0, 0.7),
            stability_score=0.92,
            shot_role="action",
            slowmo_candidates=[
                SlowMotionCandidate(
                    source_path=str(clips[0]),
                    start_sec=1.0,
                    end_sec=4.0,
                    source_fps=120.0,
                    target_fps=24.0,
                    recommended_speed=0.25,
                    slowmo_score=0.95,
                    fps_headroom_score=1.0,
                    motion_burst_score=0.9,
                    stability_score=0.92,
                    use_minterpolate=False,
                    rationale="Hero 120fps burst",
                )
            ],
        ),
        ClipProfile(
            source_path=str(clips[1]),
            duration_sec=10.0,
            fps=30.0,
            width=1920,
            height=1080,
            motion=MotionProfile(mean_magnitude=2.0, peak_magnitude=3.0, motion_class="gentle"),
            palette=_palette(70.0, 0.3),
            stability_score=0.95,
            shot_role="establishing",
        ),
        ClipProfile(
            source_path=str(clips[2]),
            duration_sec=3.0,
            fps=60.0,
            width=1920,
            height=1080,
            motion=MotionProfile(mean_magnitude=6.0, peak_magnitude=12.0, motion_class="dynamic"),
            palette=_palette(45.0, 0.8),
            stability_score=0.88,
            shot_role="detail",
        ),
        ClipProfile(
            source_path=str(clips[3]),
            duration_sec=7.0,
            fps=30.0,
            width=1920,
            height=1080,
            motion=MotionProfile(mean_magnitude=0.8, peak_magnitude=1.2, motion_class="static"),
            palette=_palette(85.0, 0.2),
            stability_score=0.97,
            shot_role="atmospheric",
        ),
    ]

    engine = StorylineEngine()
    monkeypatch.setattr(engine, "profile_clips", MagicMock(return_value=profiles))
    monkeypatch.setattr("veas.creative.storyline_engine.librosa", None)

    plan = engine.build_storyline(clips, track, theme="cinematic", task_id="STORY-02")
    acts_present = [b.act for b in plan.beats]
    for expected_act in ("hook", "setup", "rising_action", "climax", "resolution"):
        assert expected_act in acts_present

    climax_beats = [b for b in plan.beats if b.act == "climax"]
    assert climax_beats[0].narrative_role == "hero_slowmo"
    assert climax_beats[0].source_path == str(clips[0])
    assert climax_beats[0].speed_factor == 0.25

    # No consecutive beats from the same source_path when multiple clips exist
    for prev, curr in zip(plan.beats, plan.beats[1:]):
        assert prev.source_path != curr.source_path

    edl = engine.to_edl(plan)
    assert edl.task_id == "STORY-02"
    assert edl.audio_bed is not None
    assert edl.audio_bed.source_path == track
    assert len(edl.segments) == len(plan.beats)


def test_veas06_kick_band_drop_detection_and_scipy_fallback(tmp_path, monkeypatch) -> None:
    """VEAS-06 #8: 20-150 Hz kick-band onset refinement + SciPy fallback when librosa absent."""
    import wave

    import numpy as np

    import veas.creative.storyline_engine as se_mod
    from veas.creative.storyline_engine import StorylineEngine

    sr = 4000
    dur = 10.0
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    # Slow intro (0-2s) + steady 60 Hz kick pulses at 120 BPM (every 0.5s) from 2s, louder drop at 6s
    y = np.zeros_like(t)
    for beat_t in np.arange(2.0, dur, 0.5):
        amp = 1.0 if beat_t >= 6.0 else 0.45
        mask = (t >= beat_t) & (t < beat_t + 0.08)
        y[mask] += amp * np.sin(2.0 * np.pi * 65.0 * (t[mask] - beat_t))

    engine = StorylineEngine()
    ms = engine.analyze_music_array(y, sr, source_path="kick_test.wav")
    assert ms.intro_skip_sec >= 1.5
    assert 5.0 <= ms.drop_timestamp_sec <= 7.0
    assert len(ms.beat_times) >= 6

    wav_path = tmp_path / "kick.wav"
    pcm = (np.clip(y, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    monkeypatch.setattr(se_mod, "librosa", None)
    ms_fallback = engine.analyze_music(wav_path)
    assert ms_fallback.intro_skip_sec >= 1.5
    assert 5.0 <= ms_fallback.drop_timestamp_sec <= 7.0
