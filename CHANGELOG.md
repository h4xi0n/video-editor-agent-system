# Changelog

All notable changes to the Video Editor Agent System (VEAS) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added — CREA-01: Creative Intelligence Enhancement
- **Creative Intelligence Package (`veas/creative/`)**:
  - `ReferenceAnalyzer` (`veas/creative/reference_analyzer.py`): Extracts shot boundaries, k-means dominant palettes (hex + CIELAB), `librosa` audio fingerprints (BPM, beat onsets, spectral centroid, ZCR, energy envelope, tempo stability), and FFmpeg `mestimate` motion profiles.
  - `PacingEngine` (`veas/creative/pacing_engine.py`): Generates beat-aligned `PacingMap` schedules with `PacingSegment` cut points and normalized energy levels.
  - `StyleTransfer` (`veas/creative/style_transfer.py`): Derives `ColorGradeProfile` across 8 cinematic mood profiles (`golden-hour`, `neon-noir`, `desaturated-drama`, `vibrant-pop`, `cool-tech`, `warm-analog`, `cool-blue`, `neutral`) and `SubtitleStyleProfile` (`word-reveal`, `fade`, `kinetic-bounce`, `typewriter`, `none`).
  - `creative_director_ext` (`veas/creative/creative_director_ext.py`): Added `SHOT_TYPE_SEQUENCES`, `EMOTIONAL_ARC_PROMPTS`, `CINEMATOGRAPHIC_PRINCIPLES`, `build_director_prompt()`, and `build_shot_rhythm_instruction()`.
- **Domain Models (`veas/models/creative.py`)**: Added frozen Pydantic v2 models (`DominantPalette`, `AudioProfile`, `MotionProfile`, `ShotBoundary`, `ReferenceAnalysis`, `PacingSegment`, `PacingMap`, `ColorGradeProfile`, `SubtitleStyleProfile`, `CreativeStyleProfile`).
- **CLI (`veas/cli/main.py`)**: Added `veas analyze-reference` command supporting `--output json|yaml`, `--style-profile`, and `--task-id`.
- **Coordinator & Handoff Routing**: Extended `veas/models/handoff.py` and `veas/core/coordinator.py` with creative intelligence routing predicates.
- **Packaging (`pyproject.toml`)**: Added `[creative]` optional dependency extra (`pip install -e ".[creative]"`).
- **Tests**: Added 109 unit and integration tests across `tests/test_creative_models.py`, `tests/test_reference_analyzer.py`, `tests/test_pacing_engine.py`, `tests/test_style_transfer.py`, `tests/test_creative_director_ext.py`, and `tests/test_creative_integration.py` (100% coverage on `veas.models.creative`, 94.51% coverage on `veas.creative`).

## [1.0.0] — 2026-11-26

### Added — VEAS-01
- Initial 6-tier Video Editor Agent System (VEAS) framework, `veas` and `veas-lite` CLIs, Pydantic v2 EDL/handoff models, FFmpeg filtergraph compiler, and Quality Quartet auditors.
