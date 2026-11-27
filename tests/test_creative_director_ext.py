"""Unit tests for creative_director_ext prompt builders and knowledge bases."""

import pytest

from veas.creative.creative_director_ext import (
    CINEMATOGRAPHIC_PRINCIPLES,
    EMOTIONAL_ARC_PROMPTS,
    SHOT_TYPE_SEQUENCES,
    build_director_prompt,
    build_shot_rhythm_instruction,
)
from veas.creative.pacing_engine import PacingEngine

pytestmark = pytest.mark.unit


class TestBuildDirectorPrompt:
    CINEMATIC_TERMS = {
        "depth of field",
        "rack focus",
        "composition",
        "frame",
        "color palette",
        "tone",
        "mood",
        "contrast",
    }

    def test_returns_non_empty_string(self, sample_treatment, fixture_creative_style_profile):
        result = build_director_prompt(sample_treatment, fixture_creative_style_profile)
        assert isinstance(result, str)
        assert len(result) > 50

    def test_contains_cinematographic_terms(self, sample_treatment, fixture_creative_style_profile):
        result = build_director_prompt(sample_treatment, fixture_creative_style_profile).lower()
        matched = {term for term in self.CINEMATIC_TERMS if term in result}
        assert len(matched) >= 2

    def test_contains_mood_from_style_profile(self, sample_treatment, fixture_creative_style_profile):
        result = build_director_prompt(sample_treatment, fixture_creative_style_profile)
        assert fixture_creative_style_profile.color_grade.mood in result

    def test_contains_task_id(self, sample_treatment, fixture_creative_style_profile):
        result = build_director_prompt(sample_treatment, fixture_creative_style_profile)
        assert sample_treatment.task_id in result


class TestBuildShotRhythmInstruction:
    def test_returns_string_with_segment_count(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
        )
        result = build_shot_rhythm_instruction(pacing_map)
        assert isinstance(result, str)
        assert str(len(pacing_map.segments)) in result

    def test_contains_timing_information(self, fixture_reference_analysis):
        engine = PacingEngine()
        pacing_map = engine.generate_pacing_map(
            reference=fixture_reference_analysis,
            target_duration_sec=60.0,
        )
        result = build_shot_rhythm_instruction(pacing_map)
        assert "sec" in result.lower()


class TestShotTypeSequencesComplete:
    EXPECTED_KEYS = {"fast-paced", "documentary", "music-video", "cinematic"}

    def test_all_expected_keys_present(self):
        assert self.EXPECTED_KEYS.issubset(set(SHOT_TYPE_SEQUENCES.keys()))

    def test_each_sequence_non_empty(self):
        for key, sequence in SHOT_TYPE_SEQUENCES.items():
            assert len(sequence) > 0, f"Empty sequence for key '{key}'"

    def test_each_sequence_contains_valid_shot_types(self):
        valid_types = {
            "wide",
            "medium",
            "close-up",
            "extreme-close-up",
            "establishing",
            "detail",
            "cutaway",
            "insert",
        }
        for key, sequence in SHOT_TYPE_SEQUENCES.items():
            for shot in sequence:
                assert shot in valid_types, f"Unknown shot type '{shot}' in sequence '{key}'"


class TestEmotionalArcPromptsComplete:
    EXPECTED_ARC_TYPES = {"inspirational", "tension-release", "journey", "comedic"}

    def test_all_4_arc_types_present(self):
        assert self.EXPECTED_ARC_TYPES.issubset(set(EMOTIONAL_ARC_PROMPTS.keys()))

    def test_each_prompt_non_empty(self):
        for arc, prompt in EMOTIONAL_ARC_PROMPTS.items():
            assert isinstance(prompt, str) and len(prompt) > 10

    def test_cinematographic_principles_non_empty(self):
        assert len(CINEMATOGRAPHIC_PRINCIPLES) == 10
