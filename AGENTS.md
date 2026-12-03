# Video Editor Agent System (VEAS) — Universal Agent Instructions

VEAS is an autonomous 6-tier multi-agent post-production framework built on 100% local/OSS tools (Python, Pydantic v2, FFmpeg/FFprobe, NumPy, SciPy, optional librosa/scenedetect).

## 6-Tier Post-Production Pipeline

1. **Tier 1 (Creative Strategy):** `veas-director`, `veas-script`, `veas-storyteller`
2. **Tier 2 (Multimodal Intelligence):** `veas-ingest`, `veas-transcriber`, `veas-scenedetect`, `veas-slowmo-master`
3. **Tier 3 (Assembly & Synchronization):** `veas-editor`, `veas-audiosync`, `veas-transition-decider`, `veas-transitions`, `veas-photo-animator`
4. **Tier 4 (Aesthetic Finishing):** `veas-colorist`, `veas-soundengineer`, `veas-motion`, `veas-effects`, `veas-overlay`
5. **Tier 5 (Quality Control & Render):** `veas-qc-auditor` (QC Quartet), `veas-render-executor`, `veas-production-master`
6. **Tier 6 (Governance & Delivery):** `veas-master-reviewer`, `veas-documenter`, `veas-publisher`, `veas-crop-analyzer`

## CLI Commands

- `veas init` — Initialize `.veas/` workspace hierarchy
- `veas probe <file>` — Probe media container/streams via `ffprobe`
- `veas assemble "<prompt>"` — Start 6-tier coordinator state machine
- `veas analyze-reference <video>` — Extract `ReferenceAnalysis` & `CreativeStyleProfile`
- `veas detect-slowmo <paths...>` — Score slow-motion candidates and speed ramps
- `veas build-storyline --clips <dir> --music <track>` — Synthesize 5-act `StorylinePlan` & `TimelineEDL`
- `veas plan-transitions <paths...> [--enabled]` — Plan opt-in beat-aware `xfade`/`acrossfade` transitions (`--editorial auto|uniform`, `--backend auto|ffmpeg|moderngl|opencv`)
- `veas decide-transitions <paths...> [--enabled]` — Classify cut boundaries into `hard_cut`, `j_cut`/`l_cut` split-edits, and stylized transitions
- `veas plan-effects [--effect <preset>]` — Plan opt-in pure-FFmpeg visual finishing effects
- `veas analyze-crop <input> --target-ar 9:16` — Conditional focus-aware smart crop analysis
- `veas plan-photos <photo_paths...> [--motion zoom_in]` — Plan opt-in still-photo Ken Burns animation & framing
- `veas plan-overlays [--pip ...] [--watermark ...]` — Plan opt-in PiP, watermark, lower-third & blend FX overlays
- `veas master-plan --profile social_1080p` — Build broadcast/cinema `ProductionMasterPlan` & audit gates (`social_1080p`, `social_reel_punchy`, `web_4k`, `cinema_master`, `prores_hq`)
- `veas look01-grade <clip>` — Compile Look 01 16-bit `rgb48le` tetrahedral S-Log3 LUT grade (`veas/creative/luts/`)
- `veas look01-reel <clips...>` — Plan & version Look 01 `beat_sync_reel` 9:16 edit (`edit.json` + `_edit_vN.mp4`, `social_reel_punchy` at `-8.0 LUFS`)
- `veas qc <file>` — Run Quality Control Quartet
- `veas-lite cut|sync|caption|duck` — Single-turn fast-path FFmpeg operations

## Zero-Token Routing & Skills

Specialist skills live in `skills/<skill-name>/SKILL.md`. Coordinator routing (`veas/core/coordinator.py`) dispatches deterministically via boolean flags on `HandoffBrief` (`slow_motion`, `storyline_build`, `transition_decide`, `cinematic_transitions`, `cinematic_effects`, `smart_crop`, `photo_integration`, `overlay_enabled`, `production_master`, `analyze_reference`, `audio_sync`, `color_grade`, `creative_grade`, `sidechain_ducking`, `kinetic_subtitles`, `run_qc`, `vertical_reframe`, `learn_trends`, `apply_trends`, `look01_reel`). Optional `[segmentation]` extra (`rembg`) powers subject cut-out overlays.
