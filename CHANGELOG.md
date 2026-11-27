# Changelog

All notable changes to the Video Editor Agent System (VEAS) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added — VEAS-04: Photo-to-Video Animator, Overlay Agent & Production Master
- **Photo-to-Video Animator (`veas/creative/photo_engine.py`, `veas-photo-animator`)**:
  - Added `PhotoToVideoEngine` and `PHOTO_MOTION_PRESETS` (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `static_clean`) with `blur_pillarbox` vs. `crop_fill` aspect-ratio framing and beat-aligned durations (`--beats` / `--bpm`).
  - Added `veas plan-photos` CLI command supporting `--enabled/--disabled`, `--motion`, `--framing`, `--duration`, `--beats`, `--bpm`, `--width`, `--height`, `--fps`, `--json`, `--output`, and `--task-id`.
- **Overlay Agent (`veas/creative/overlay_engine.py`, `veas-overlay`)**:
  - Added `OverlayEngine` for opt-in visual compositing of Picture-in-Picture (`pip`), watermarks (`watermark`), timed lower-thirds (`lower_third`), and blend-mode overlays (`blend_fx` with `screen`, `overlay`, `lighten`, `add`, `multiply`).
  - Added `veas plan-overlays` CLI command supporting `--enabled/--disabled`, `--pip`, `--watermark`/`--logo`, `--lower-third`, `--blend-fx`, `--position`, `--opacity`, `--blend-mode`, `--start`, `--end`, `--json`, `--output`, and `--task-id`.
- **Production Master Agent (`veas/creative/production_master.py`, `veas-production-master`)**:
  - Added `ProductionMaster` and `MASTERING_PRESETS` (`social_1080p`, `web_4k`, `cinema_master`, `prores_hq`) with BT.709 color tagging, `highpass` + `loudnorm` + `alimiter` audio mastering, optional `cas`/`unsharp` sharpening, and `audit_edl()` pre-delivery quality gates.
  - Added `veas master-plan` CLI command supporting `--profile`/`--preset`, `--lufs`, `--sharpen/--no-sharpen`, `--cas/--unsharp`, `--width`, `--height`, `--fps`, `--json`, `--output`, and `--task-id`.
- **Verification**: `uv run pytest tests/ -v` passed `249 passed in 2.03s` (`0` failed, `0` skipped) and `uv run ruff check veas tests` passed (`All checks passed!`).

### Added — VEAS-03: Opt-In Cinematic Transitions, Visual Effects & Smart Crop Analysis
- **Cinematic Transitions Agent (`veas/creative/transitions_engine.py`, `veas-transitions`)**:
  - Added `TransitionsEngine` and `TRANSITION_PRESETS` (`dissolve`, `smoothleft`, `smoothright`, `wipeleft`, `fadeblack`, `circleopen`, `zoomin`, `radial`, `whip_pan`, `luma_fade`) for opt-in (`--enabled/--disabled`) beat-aware `xfade` / `acrossfade` transition planning.
  - Added `veas plan-transitions` CLI command supporting `--enabled/--disabled`, `--preset`, `--duration`, `--beats`, `--json`, `--output`, and `--task-id`.
- **Cinematic Effects Agent (`veas/creative/effects_engine.py`, `veas-effects`)**:
  - Added `EffectsEngine` and `EFFECT_PRESETS` (`film_grain`, `vignette`, `halation_glow`, `cinemascope`, `chromatic_aberration`, `ken_burns`, `beat_flash`, `handheld_micro`) for opt-in pure-FFmpeg visual finishing and motion effects.
  - Added `veas plan-effects` CLI command supporting `--effect`, `--enabled/--disabled`, `--intensity`, `--beats`, `--json`, `--output`, and `--task-id`.
- **Smart Crop Analysis (`veas/creative/crop_analyzer.py`, `veas-crop-analyzer`)**:
  - Added `CropAnalyzer`, `parse_aspect_ratio()`, and `is_crop_required()` for conditional aspect-ratio cropping (only when `|src_ar - dst_ar| / dst_ar > tolerance`, e.g., `16:9` → `9:16`) with automatic face/motion/edge-saliency focus detection.
  - Added `veas analyze-crop` CLI command supporting `--target-ar`, `--tolerance`, `--sample-fps`, `--json`, and `--output`.
- **Verification**: `uv run pytest tests/ -v` passed `219 passed in 2.02s` (`0` failed, `0` skipped) and `uv run ruff check veas tests` passed (`All checks passed!`).

### Added — VEAS-02: Slow-Motion Master, Storyline Architect & Universal Agent Compatibility
- **Slow-Motion Master (`veas/creative/slowmo_master.py`, `skills/veas-slowmo-master/`)**:
  - Added `SlowMoMaster` and `collect_video_paths()` for automated slow-motion candidate detection, FPS-headroom/motion-burst/stability scoring, 3-phase speed-ramp decomposition (`ramp_in`, `slowmo_hold`, `ramp_out`, or `constant`), native HFR `setpts` vs. `minterpolate` optical flow selection, and audio modes (`mute_to_music`, `pitch_preserve`, `ambient_dip`).
  - Added `veas detect-slowmo` CLI command supporting `--target-fps`, `--min-confidence`, `--audio-mode`, `--json`, `--filtergraph`, `--output`, and `--task-id`.
- **Storyline Architect (`veas/creative/storyline_engine.py`, `skills/veas-storyteller/`)**:
  - Added `StorylineEngine` to profile raw clips (`establishing`, `action`, `detail`, `atmospheric`), analyze music BPM/beat grids/drops, and synthesize 5-act narrative storylines (`Hook -> Setup -> Rising Action -> Climax -> Resolution`) exportable to `TimelineEDL`.
  - Added `veas build-storyline` CLI command supporting `--clips`, `--music`, `--theme`, `--target-duration`, `--json`, `--output`, `--edl-out`, and `--task-id`.
- **Domain Models (`veas/models/creative.py`)**: Added `SlowMotionCandidate`, `SpeedRampSegment`, `SlowMotionPlan`, `ClipProfile`, `MusicZone`, `MusicStructure`, `StoryBeat`, and `StorylinePlan`.
- **Universal AI Agent Compatibility & Installers (`install.ps1`, `install.sh`)**:
  - Added cross-agent adapters: `CLAUDE.md`, `.claude-plugin/plugin.json`, `.cursor/rules/veas.mdc`, `.cursor/commands/` (`veas.md`, `veas-lite.md`), `AGENTS.md`, `.windsurfrules`, `.clinerules`, and `.github/copilot-instructions.md`.
  - Updated `install.ps1` and `install.sh` with `-Target`/`--target` (`all`, `antigravity`, `claude`, `cursor`, `codex`, `windsurf`, `copilot`), `-Workspace`/`--workspace`, and `-Force`/`--force`.
- **Verification**: Full test suite (`pytest tests/ -v`) passed `183 passed` (including `5/5` in `tests/test_slowmo_master.py` and `3/3` in `tests/test_storyline_engine.py`) and `ruff check veas tests` passed. (Targeted `--cov` run currently blocked by `numpy` `ImportError` in `tests/conftest.py` under `pytest-cov`.)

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
