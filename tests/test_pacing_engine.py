"""Unit tests for PacingEngine."""

import pytest

from tests.conftest import FIXTURE_BEAT_TIMES_120BPM, FIXTURE_BEAT_TIMES_128BPM
from veas.creative.pacing_engine import PacingEngine
from veas.models.creative import AudioProfile, PacingMap

pytestmark = pytest.mark.unit


class TestBeatSyncCuts:
    def test_cut_points_within_target_duration(self):
        engine = PacingEngine()
        cuts = engine.beat_sync_cuts(
            beat_times=FIXTURE_BEAT_TIMES_120BPM,
            target_duration_sec=10.0,
        )
        assert len(cuts) > 0
        assert all(c <= 10.0 for c in cuts)

    def test_cut_points_are_sorted(self):
        engine = PacingEngine()
        cuts = engine.beat_sync_cuts(
            beat_times=FIXTURE_BEAT_TIMES_128BPM,
            target_duration_sec=30.0,
        )
        assert cuts == sorted(cuts)

    def test_empty_beat_times_returns_empty(self):
        engine = PacingEngine()
        cuts = engine.beat_sync_cuts(beat_times=[], target_duration_sec=10.0)
        assert cuts == []

    def test_cut_frequency_respects_min_interval(self):
        engine = PacingEngine(min_cut_interval_sec=0.5)
        cuts = engine.beat_sync_cuts(
            beat_times=FIXTURE_BEAT_TIMES_128BPM,
            target_duration_sec=30.0,
        )
        for i in range(1, len(cuts)):
            assert cuts[i] - cuts[i - 1] >= 0.49


class TestSelectRhythmPattern:
    def test_fast_gives_fast_paced(self, fixture_reference_analysis):
        engine = PacingEngine()
        assert engine.select_rhythm_pattern(fixture_reference_analysis) == "fast-paced"

    def test_music_video_cut_rhythm(self, fixture_reference_analysis):
        ra = fixture_reference_analysis.model_copy(update={"cut_rhythm_class": "music-video"})
        engine = PacingEngine()
        assert engine.select_rhythm_pattern(ra) == "music-video"

    def test_slow_gives_documentary(self, fixture_reference_analysis):
        ra = fixture_reference_analysis.model_copy(update={"cut_rhythm_class": "slow"})
        engine = PacingEngine()
        assert engine.select_rhythm_pattern(ra) == "documentary"

    def test_moderate_gives_cinematic(self, fixture_reference_analysis):
        ra = fixture_reference_analysis.model_copy(update={"cut_rhythm_class": "moderate"})
        engine = PacingEngine()
        assert engine.select_rhythm_pattern(ra) == "cinematic"


class TestGeneratePacingMap:
    def test_total_duration_matches_target(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
        )
        assert isinstance(pacing_map, PacingMap)
        assert pacing_map.total_duration_sec == pytest.approx(60.0)
        assert pacing_map.beat_aligned is True

    def test_segments_non_empty(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
        )
        assert len(pacing_map.segments) > 0

    def test_segment_durations_sum_to_total(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
        )
        total = sum(seg.duration_sec for seg in pacing_map.segments)
        assert total == pytest.approx(pacing_map.total_duration_sec, abs=0.01)

    def test_non_beat_aligned_fallback(self, fixture_reference_analysis):
        quiet_audio = AudioProfile(
            bpm=55.0,
            beat_times=[],
            spectral_centroid_mean=1000.0,
            zcr_mean=0.02,
            energy_envelope=[],
            tempo_stability=0.0,
        )
        ra = fixture_reference_analysis.model_copy(update={"audio": quiet_audio})
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(ra, target_duration_sec=20.0)
        assert pacing_map.beat_aligned is False
        assert len(pacing_map.segments) >= 1


class TestEmotionalArc:
    def test_inspirational_arc_increases_energy(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
            arc_type="inspirational",
        )
        energy_levels = [seg.energy_level for seg in pacing_map.segments]
        mid = len(energy_levels) // 2
        assert sum(energy_levels[mid:]) / len(energy_levels[mid:]) > (
            sum(energy_levels[:mid]) / len(energy_levels[:mid])
        )

    def test_tension_release_arc(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
            arc_type="tension-release",
        )
        energy_levels = [seg.energy_level for seg in pacing_map.segments]
        peak_idx = energy_levels.index(max(energy_levels))
        assert 0 < peak_idx < len(energy_levels) - 1
