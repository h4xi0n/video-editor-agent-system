# Video Editor Agent System (VEAS)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python: 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

An autonomous, open-source, prompt-driven multi-agent post-production engineering framework modeled directly upon the deterministic 6-tier architecture of the Multi-Agent System (MAS 1.9.0).

VEAS decouples **creative intent** (narrative pacing, tone, and editorial direction) from **mechanical execution** (filtergraph construction, timestamp management, sample clock drift compensation, color transforms, audio ducking, and render compilation).

---

## Architectural System Topology

```
+---------------------------------------------------------------------------------------------------------+
|                                    VEAS ARCHITECTURAL SYSTEM TOPOLOGY                                   |
+---------------------------------------------------------------------------------------------------------+
                                                 |
                               [User Natural Language Prompt / CLI]
                                                 |
                                                 v
                              +------------------------------------+
                              |     Interface & Entrypoint Layer   |
                              |   - veas CLI (Full 6-Tier Assembly)|
                              |   - veas-lite CLI (Fast Sub-Turn)  |
                              |   - Antigravity Plugin Skills      |
                              +------------------+-----------------+
                                                 |
                                                 v
                              +------------------------------------+
                              |   Tier 0: Deterministic Router     |
                              |       (veas-coordinator)           |
                              | - Zero-token predicate evaluation  |
                              | - Handoff state machine (.veas/)   |
                              | - Automated remediation routing    |
                              +------------------+-----------------+
                                                 |
                    +----------------------------+----------------------------+
                    |                                                         |
                    v                                                         v
+---------------------------------------+                 +---------------------------------------+
|   Tier 1: Creative Strategy           |                 |   Tier 2: Acoustic & Visual Intel     |
|   - veas-director (Treatment / Arc)   |                 |   - veas-ingest (ffprobe manifests)   |
|   - veas-script (Take & Script Match) |                 |   - veas-transcriber (faster-whisper) |
|                                       |                 |   - veas-scenedetect (PySceneDetect)  |
+-------------------+-------------------+                 +-------------------+-------------------+
                    |                                                         |
                    +----------------------------+----------------------------+
                                                 |
                                                 v
                              +------------------------------------+
                              |   Tier 3: Editorial Assembly & Sync|
                              |   - veas-audiosync (FFT cross-corr)|
                              |   - veas-editor (Pydantic v2 EDL)  |
                              +------------------+-----------------+
                                                 |
                                                 v
                              +------------------------------------+
                              |   Tier 4: Finishing & Aesthetics   |
                              |   - veas-colorist (3D LUT, Curves) |
                              |   - veas-soundengineer (EBU R128)  |
                              |   - veas-motion (Kinetic Subtitles)|
                              +------------------+-----------------+
                                                 |
                                                 v
                              +------------------------------------+
                              |   Tier 5: Quality Quartet & Render |
                              |   - veas-render-executor (FFmpeg)  |
                              |   - veas-avsync-auditor (|dt|<=20ms|
                              |   - veas-color-auditor (Gamut/Clip)|
                              |   - veas-loudness-auditor (LUFS/TP)|
                              +------------------+-----------------+
                                                 |
                                                 v
                              +------------------------------------+
                              |   Tier 6: Governance & Delivery    |
                              |   - veas-master-reviewer (Step 0-0o|
                              |   - veas-documenter (Manifest/SHA) |
                              |   - veas-publisher (16:9 & 9:16)   |
                              +------------------------------------+
```

---

## 6-Tier Agent Taxonomy

| Tier | Agent | Role & Contract |
|:---|:---|:---|
| **Tier 0** | `veas-coordinator` | Evaluates zero-token routing predicates (`AUDIO_SYNC`, `COLOR_GRADE`, `LITE_MODE`) and dispatches specialists. |
| **Tier 1** | `veas-director` | Defines narrative arc, pacing directives, emotional tone, and scene boundaries. |
| **Tier 1** | `veas-storyteller` | Synthesizes 5-act narrative storylines (`Hook -> Setup -> Rising Action -> Climax -> Resolution`) from raw clips and music tracks (`StorylineEngine`). |
| **Tier 1** | `veas-script` | Matches script blocks against spoken takes, selects best takes, and identifies outtakes. |
| **Tier 2** | `veas-ingest` | Runs `ffprobe` stream discovery and generates immutable `MediaProbeManifest` JSON files. |
| **Tier 2** | `veas-transcriber` | Transcribes speech locally via `faster-whisper`, generating word-level timestamped transcripts. |
| **Tier 2** | `veas-scenedetect` | Identifies visual scene cuts and exports keyframes via content-aware shot detection. |
| **Tier 3** | `veas-audiosync` | Solves acoustic delay $\Delta t$ between scratch audio and studio mics via FFT cross-correlation. |
| **Tier 3** | `veas-editor` | Generates declarative Pydantic v2 `TimelineEDL` models, cutting dead air and assembling tracks. |
| **Tier 3** | `veas-slowmo-master` | Detects cinematic slow-motion candidates, builds speed-ramp segments, and selects native HFR `setpts` vs. `minterpolate` optical flow (`SlowMoMaster`). |
| **Tier 3** | `veas-transition-decider` | Classifies adjacent cut boundaries into `hard_cut`, `j_cut`/`l_cut` split-edits, and stylized transitions (`TransitionDecider`) using zero-token deterministic rules. |
| **Tier 3** | `veas-transitions` | Plans opt-in, beat-aware transitions (`TransitionsEngine`) across Tier A FFmpeg (`xfade`/`acrossfade`, `custom` expressions, split-edits) and optional Tier B (`moderngl`/`opencv`) backends, plus `flare_leak` optical blends and peak-aligned SFX. |
| **Tier 3** | `veas-photo-animator` | Animates still photos with Ken Burns motion presets, aspect-ratio framing, and beat-aligned durations (`PhotoToVideoEngine`). |
| **Tier 4** | `veas-colorist` | Injects 3D LUTs, parametric tone curves, and ensures Rec.709 broadcast legal gamut. |
| **Tier 4** | `veas-soundengineer`| Balances audio dialogue, applies sidechain ducking (-14 dB), and masters to EBU R128 (-14 LUFS). |
| **Tier 4** | `veas-motion` | Generates word-highlighted ASS subtitles and graphic overlays. |
| **Tier 4** | `veas-effects` | Applies opt-in pure-FFmpeg visual finishing and motion effects (`EffectsEngine`). |
| **Tier 4** | `veas-overlay` | Composites opt-in Picture-in-Picture, watermarks, timed lower-thirds, and blend-mode overlays (`OverlayEngine`). |
| **Tier 4** | `veas-crop-analyzer` | Conditionally analyzes aspect ratios (`16:9` → `9:16`, `4:5`, `1:1`) with face/motion/edge-saliency focus detection (`CropAnalyzer`). |
| **Tier 5** | `veas-production-master` | Builds broadcast/cinema mastering plans (BT.709, `highpass` + `loudnorm` + `alimiter`) and runs `audit_edl()` quality gates (`ProductionMaster`). |
| **Tier 5** | `veas-qc-auditor` | Dispatches the **Quality Quartet** (`avsync`, `color`, `loudness`, `render`) plus optional Earshot-style `transition_audio` QC to verify broadcast readiness. |
| **Tier 5** | `veas-render-executor` | Compiles optimized FFmpeg filtergraphs and streams hardware-accelerated transcoding. |
| **Tier 6** | `veas-master-reviewer`| Enforces Step 0–0o review gates; verifies QC audit reports before final signoff. |
| **Tier 6** | `veas-documenter` | Generates immutable `RenderManifest` JSON files with SHA-256 asset checksums and changelogs. |
| **Tier 6** | `veas-publisher` | Produces release packages, master 16:9 renders, and 9:16 vertical social reframes. |
| **Fast** | `veas-lite` | Sub-turn single-command pipeline for instant cuts, quick audio sync, captions, and ducking. |

---

## Core Invariants & Engineering Guarantees

1. **100% Local, Air-Gapped Execution**:
   - Zero SaaS API dependencies or third-party cloud costs.
   - All models run locally on host CPU/GPU (`faster-whisper`, local FFmpeg/FFprobe binaries).
2. **Out-of-Core Memory Safety (OOM Prevention)**:
   - Python code never loads uncompressed 4K video frames into system RAM.
   - Audio PCM streams directly from FFmpeg pipes into compact NumPy arrays ($16\text{ kHz}$ mono $\approx 32\text{ kB/s}$).
3. **Lossless Stream-Copy vs. Frame-Accurate Hybrid**:
   - Pure keyframe cuts execute via `-c copy` in $< 2.0\text{ seconds}$ without generational compression loss.
   - Complex transitions, color grading, ducking, and subtitle burns execute in single-pass complex filtergraphs (`-filter_complex`).
4. **Windows-Safe Path Sanitization**:
   - Automatically escapes drive colons (`C\:/path/to/lut.cube`), normalizes slashes, and offloads $> 4,000$ character filtergraphs to temporary script files via `-filter_complex_script`.
5. **Quality Control Quartet & Transition Audio QC**:
   - Automatically audits AV sync skew ($|\Delta t| \le 20\text{ ms}$), luminance gamut clipping ($\le 0.5\%$), integrated loudness ($-14\text{ LUFS} \pm 0.5$), and container MOOV atom placement.
   - When transition SFX are enabled, Earshot-style `transition_audio` QC verifies SFX peak-to-midpoint sync ($\le 40\text{ ms}$), zero window collisions, and true peak headroom ($\le -1.0\text{ dBTP}$).

---

## Installation

### Prerequisites
- **Python**: 3.11 or 3.12
- **FFmpeg**: v5.0+ installed and available on PATH (`ffmpeg` and `ffprobe`)
- **uv**: Modern, blazing fast Python package manager

### Windows (PowerShell)
```powershell
git clone https://github.com/h4xi0n/video-editor-agent-system.git
cd video-editor-agent-system
.\install.ps1

# Install for a specific AI agent target or external workspace:
.\install.ps1 -Target claude
.\install.ps1 -Target cursor -Workspace "C:\path\to\project" -Force
```

### Linux / macOS (Bash)
```bash
git clone https://github.com/h4xi0n/video-editor-agent-system.git
cd video-editor-agent-system
chmod +x install.sh
./install.sh

# Install for a specific AI agent target or external workspace:
./install.sh --target codex
./install.sh --target cursor --workspace /path/to/project --force
```

### Optional Extras

Install only the capability groups you need:

```bash
# Core AI transcription (faster-whisper) and scene detection (scenedetect)
pip install -e ".[ai,scenes]"

# Creative Intelligence: reference analysis, beat-synced pacing, style transfer & trend clustering
# (scenedetect[opencv], librosa, scikit-image, scikit-learn)
pip install -e ".[creative]"

# GPU Transition Shaders: Tier B headless GLSL synthesis (moderngl + bundled MIT gl-transitions)
pip install -e ".[gpu]"

# Multilingual & Indic Text Rendering (skia-python, pillow)
pip install -e ".[fonts]"

# Color Science & 3D LUT Synthesis (colour-science, pillow-lut)
pip install -e ".[color]"

# Subject Cut-Out Overlays & Background Segmentation (rembg, pillow)
pip install -e ".[segmentation]"

# Trending Audio Discovery & Identification (yt-dlp, ytmusicapi, shazamio)
pip install -e ".[audio]"

# Opt-in Instagram Trending Audio Lookup (instagrapi)
pip install -e ".[social]"

# Development & Test Suite (pytest, pytest-cov, ruff)
pip install -e ".[dev]"
```

---

## Universal AI Agent System Compatibility

VEAS ships native adapter manifests, rules, and skill links so any major agentic IDE or CLI can orchestrate its 6-tier post-production pipeline:

| AI Agent System | Adapter Files & Locations | Installer Target (`-Target` / `--target`) |
|:---|:---|:---|
| **Antigravity** | `plugin.json`, `skills/`, `rules/` (linked to `~/.gemini/config/plugins/video-editor-agent-system`) | `antigravity` |
| **Claude Code** | `CLAUDE.md` + `.claude-plugin/plugin.json` + `~/.claude/skills/` | `claude` |
| **Cursor** | `.cursor/rules/veas.mdc` + `.cursor/commands/` (`veas.md`, `veas-lite.md`) + `~/.cursor/skills/` | `cursor` |
| **OpenAI Codex CLI** | `AGENTS.md` + `skills/` (linked to `~/.codex/skills/`) | `codex` |
| **Windsurf** | `.windsurfrules` (copied into `-Workspace` / `--workspace`) | `windsurf` |
| **Cline** | `.clinerules` (copied into `-Workspace` / `--workspace`) | `all` (via `-Workspace` / `--workspace`) |
| **GitHub Copilot** | `.github/copilot-instructions.md` (copied into `-Workspace` / `--workspace`) | `copilot` |

Use `-Target all` (default) to configure all supported targets, and pass `-Workspace <path>` (`--workspace <path>`) with optional `-Force` (`--force`) to copy workspace-level adapters (`AGENTS.md`, `CLAUDE.md`, `.windsurfrules`, `.clinerules`, `.github/copilot-instructions.md`, `.cursor/rules/veas.mdc`) into an external project.

---

## Creative Intelligence Layer (`veas/creative/`)

VEAS includes a modular **Creative Intelligence Layer** for reference-driven filmmaking. Supplying a reference clip allows VEAS to extract its visual rhythm, acoustic cadence, color language, and motion grammar, and translate them into deterministic Pydantic v2 profiles (`veas/models/creative.py`):

- **`ReferenceAnalyzer`** (`veas/creative/reference_analyzer.py`): Extracts shot boundaries, k-means dominant color palettes (hex + CIELAB), `librosa` audio fingerprints (BPM, beat onsets, spectral centroid, ZCR, energy envelope, tempo stability), FFmpeg `mestimate` motion profiles (`static`, `gentle`, `dynamic`, `frantic`), and reference text styles/cutouts (`extract_text_style`, `extract_text_cutout`) into a `ReferenceAnalysis`.
- **`PacingEngine`** (`veas/creative/pacing_engine.py`): Generates a beat-aligned `PacingMap` with `PacingSegment` cut points and normalized energy levels from a `ReferenceAnalysis`.
- **`StyleTransfer`** (`veas/creative/style_transfer.py`): Derives a `ColorGradeProfile` (matching one of 8 cinematic mood profiles and resolving synthesized 33³ `.cube` LUTs via `resolve_mood_lut`) and a `SubtitleStyleProfile` (`word-reveal`, `fade`, `kinetic-bounce`, `typewriter`, or `none`) from reference palette, audio, and motion characteristics, with optional trend-profile blending.
- **Creative Trend & Style Memory (`TrendLearner`)** (`veas/creative/trend_learner.py`): Two-layer local store (`.veas/creative/observations.jsonl` + atomic `style_memory.json`, plus opt-in `--global` `~/.veas/creative/`) with QC/feedback weighting (`PASS=1.2`, `WARNING=0.6`, `FAIL=0.0`), EMA centroids, `TrendDelta`, `GaussianMixture`/NumPy `StyleArchetype` clustering, and auto-updating sanitized skill sidecars (`skills/{veas-director,veas}/references/learned_trends.md`).
- **Multilingual Fonts & Indic PNG Text Renderer (`FontManager`, `TextRenderer`)** (`veas/creative/font_manager.py`, `veas/creative/text_renderer.py`, `veas/creative/data/font_catalog.yaml`): On-demand license-aware catalog of 17 `OFL-1.1` font families (with Malayalam `ml` & Hindi `hi` support) cached in `.veas/fonts/oss/` plus a `.veas/fonts/personal/` `PERSONAL_USE_ONLY` slot, paired with `skia-python`/`Pillow+raqm` RGBA PNG text rendering (`.veas/cache/text_overlays/`) and `:fontsdir=` libass integration.
- **License-Aware 3D LUT Pipeline & Look 01 S-Log3 Grading (`LutManager`)** (`veas/creative/lut_manager.py`, `veas/creative/data/lut_catalog.yaml`, `veas/creative/luts/`): Two-tier catalog of 6 vetted `MIT`/`BSD-3-Clause` `.cube` LUTs fetched on-demand to `.veas/luts/oss/` with traversal/header/SHA-256 verification, a `.veas/luts/personal/` `PERSONAL_USE_ONLY` slot, pure-NumPy 33³ `.cube` mood synthesis (`.veas/luts/generated/`), and bundled `Look01_TealOrange_Master_SLog3_65.cube` / `_33.cube` compiled with 16-bit `rgb48le` tetrahedral `lut3d` and 480-frame chunked encoding (`execute_chunked_encode` in `veas/engine/runner.py`).
- **Trending Audio Discovery (`AudioDiscoveryService`)** (`veas/creative/audio_discovery.py`): Tiered audio discovery and caching (`.veas/audio_cache/`) supporting `ytmusicapi` + `yt-dlp` by default, opt-in `[social]` `instagrapi` lookup, `OpenverseSfxClient(category="music")` CC0/PDM fallback, optional `shazamio` identification, `ffprobe` validation, and `commercial_reference_only` license warnings.
- **`creative_director_ext`** (`veas/creative/creative_director_ext.py`): Provides `SHOT_TYPE_SEQUENCES`, `EMOTIONAL_ARC_PROMPTS`, `CINEMATOGRAPHIC_PRINCIPLES`, `build_director_prompt()`, and `build_shot_rhythm_instruction()` for director prompt enrichment.
- **Slow-Motion Master (`veas-slowmo-master` / `SlowMoMaster`)** (`veas/creative/slowmo_master.py`): Automatically detects cinematic slow-motion candidates using FPS headroom, motion-burst, 30p-in-60p duplicate-frame detection, and stability scoring; decomposes candidates into 3-phase cubic ease-in/out speed-ramps (`ramp_in`, `slowmo_hold`, `ramp_out`) or `constant` holds; selects native HFR `setpts` vs. `minterpolate` optical flow (`use_minterpolate = (source_fps * rec_speed) < (eff_target_fps * 0.8)`); and supports `mute_to_music`, `pitch_preserve`, and `ambient_dip` audio modes.
- **Storyline Architect (`veas-storyteller` / `StorylineEngine`)** (`veas/creative/storyline_engine.py`): Profiles raw video clips (motion, CIELAB dominant palette, stability, and `shot_role`: `establishing`, `action`, `detail`, `atmospheric`) and analyzes music tracks (BPM, beat grid, 20–150 Hz SciPy kick-band energy via `analyze_kick_band`, energy envelope, drop timestamp) to synthesize a 5-act narrative storyline (`Hook -> Setup -> Rising Action -> Climax -> Resolution`) exportable as a `StorylinePlan` and `TimelineEDL`.
- **Editorial Transition Decider (`veas-transition-decider` / `TransitionDecider`)** (`veas/creative/transition_decider.py`): Zero-token deterministic cut-boundary classifier (`veas decide-transitions`) that evaluates act boundaries, scene deltas (`>= 0.60`), beat energy (`>= 0.75`), and speech overlap intervals to assign `hard_cut` (keeping `STREAM_COPY` eligibility when hard-cut-only), `j_cut` / `l_cut` split-edits (`0.5–1.5s` audio lead/linger), or stylized `transition` directives under a strict `--enabled/--disabled` opt-in gate, plus `beat_sync_reel` editorial grammar (`strip_transition`, `wheel_portal`, forbidden-preset validation).
- **Cinematic Transitions Agent (`veas-transitions` / `TransitionsEngine`)** (`veas/creative/transitions_engine.py`): Opt-in (`--enabled/--disabled`) beat-aware transition planner supporting `--editorial auto|uniform`, `--backend auto|ffmpeg|moderngl|opencv`, and 18 curated `TRANSITION_PRESETS` (`dissolve`, `smoothleft`, `smoothright`, `wipeleft`, `fadeblack`, `circleopen`, `zoomin`, `radial`, `whip_pan`, `luma_fade`, `flare_leak`, `cross_zoom`, `directional_warp`, `glitch_displace`, `linear_blur`, `hblur`, `pixelize`, `diag_wipe`), including optical light-leak screen-blend transitions (procedural `gblur` + `colorbalance` or custom `--flare-asset` clip) and opt-in transition SFX (`--sfx`, `--sfx-preset`, `--sfx-path`).
- **Tiered OSS Transition Backends (`ModernGLTransitionRenderer`, `OpenCVFlowTransitionRenderer`)** (`veas/creative/transition_backends.py`, `veas/creative/shaders/`): Tier A runs 100% in FFmpeg (`ffmpeg_xfade`, `ffmpeg_custom` using `xfade=transition=custom:expr=...` for `luma_fade`/`whip_pan`, and `acrossfade` + `apad` for `j_cut`/`l_cut` audio overlaps); optional Tier B supports headless GPU GLSL shaders via `[gpu]` `moderngl` (`moderngl_glsl` with bundled MIT `gl-transitions` shaders: `cross_zoom`, `directional_warp`, `glitch_displace`, `linear_blur`, `pixelize`) and OpenCV Farneback optical-flow synthesis (`opencv_flow`), falling back deterministically to Tier A when optional dependencies or GPU contexts are unavailable.
- **Procedural Transition SFX Engine (`SfxEngine`)** (`veas/creative/sfx_engine.py`): Synthesizes 100% offline FFmpeg `lavfi` (`anoisesrc`/`aevalsrc`) transition sound effects (`whoosh_soft`, `whoosh_whip`, `riser`, `impact_sub`, `flare_shimmer`) and builds frame-exact peak-to-midpoint alignment (`adelay`/`atrim`, `normalize=0` `amix` bus) routed through `loudnorm` (`TP=-1.0`).
- **Openverse CC0 SFX Cache (`OpenverseSfxClient`)** (`veas/creative/sfx_fetcher.py`): Explicit stdlib `urllib.request` client (`veas fetch-sfx`) that searches Openverse for `cc0`/`pdm` sound effects, downloads them to `.veas/sfx_cache/`, and records attribution in `index.json` (never invoked during filtergraph compilation).
- **Earshot-Style Transition Audio QC** (`veas/engine/qc/transition_audio.py`): `audit_transition_audio` validates rendered transition SFX sync-to-picture ($\le 40.0\text{ ms}$), SFX window collision count ($0$), and true peak headroom ($\le -1.0\text{ dBTP}$).
- **Cinematic Effects Agent (`veas-effects` / `EffectsEngine`)** (`veas/creative/effects_engine.py`): Opt-in pure-FFmpeg visual finishing and motion effects planner supporting 8 `EFFECT_PRESETS` (`film_grain`, `vignette`, `halation_glow`, `cinemascope`, `chromatic_aberration`, `ken_burns`, `beat_flash`, `handheld_micro`).
- **Smart Crop Analysis (`veas-crop-analyzer` / `CropAnalyzer`)** (`veas/creative/crop_analyzer.py`): Conditional aspect-ratio cropping (`is_crop_required` checks `|src_ar - dst_ar| / dst_ar > tolerance`, only cropping when required, e.g., `16:9` → `9:16`) with automatic face/motion/edge-saliency focus detection.
- **Photo-to-Video Animator (`veas-photo-animator` / `PhotoToVideoEngine`)** (`veas/creative/photo_engine.py`): Opt-in still-photo animation and aspect-ratio framing engine supporting 5 Ken Burns motion presets (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `static_clean`), `blur_pillarbox` vs. `crop_fill` framing, and beat-aligned durations (`--beats` / `--bpm`).
- **Overlay Agent (`veas-overlay` / `OverlayEngine`)** (`veas/creative/overlay_engine.py`): Opt-in visual compositing engine supporting Picture-in-Picture (`pip`), watermarks (`watermark`), timed lower-thirds (`lower_third`), blend-mode overlays (`blend_fx` with `screen`, `overlay`, `lighten`, `add`, `multiply`), PNG text overlays, and optional `[segmentation]` `rembg` subject cut-out ride-ins with B&W background bands.
- **Production Master Agent (`veas-production-master` / `ProductionMaster`)** (`veas/creative/production_master.py`): Broadcast and cinema mastering planner supporting 5 `MASTERING_PRESETS` (`social_1080p`, `social_reel_punchy`, `web_4k`, `cinema_master`, `prores_hq`), BT.709 color tagging, `highpass` + `loudnorm` + `alimiter` audio mastering, optional `cas`/`unsharp` sharpening, and `audit_edl()` pre-delivery quality gates.

### 8 Cinematic Mood Profiles

| Mood | LUT | Characteristics |
|:---|:---|:---|
| `golden-hour` | `golden_hour.cube` | Warm, bright highlights and lifted golden midtones |
| `neon-noir` | `neon_noir.cube` | Deep cool shadows, high contrast, saturated neon highlights |
| `desaturated-drama` | `desaturated_drama.cube` | Muted saturation with elevated contrast |
| `vibrant-pop` | `vibrant_pop.cube` | High saturation and lively midtones for high-BPM edits |
| `cool-tech` | `cool_tech.cube` | Crisp blue-tinted midtones/highlights with controlled saturation |
| `warm-analog` | `warm_analog.cube` | Softened contrast with warm filmic shadows and midtones |
| `cool-blue` | `cool_blue.cube` | Cool blue cast with lower saturation |
| `neutral` | `neutral.cube` | Unmodified baseline color balance |

---

## CLI Usage

### Full 6-Tier Assembly Mode (`veas`)
```powershell
# 1. Initialize VEAS workspace in current project
veas init

# 2. Inspect media container and streams
veas probe assets/raw_take.mp4

# 3. Analyze a reference video for pacing, color, and motion fingerprints
veas analyze-reference assets/reference.mp4 --output json --style-profile --task-id CREA-01
# Options:
#   --output, -o [json|yaml]   Output serialization format (default: json)
#   --style-profile            Also derive and emit CreativeStyleProfile (color grade + subtitle style)
#   --task-id, -t TEXT         Task ID used to scope output files in .veas/context/creative/ (default: VEAS-01)
#   --learn / --no-learn       Record reference style observation into .veas/creative/ trend memory (default: learn)
#   --tags TEXT                Comma-separated style tags to attach to the recorded observation
#   --global                   Also mirror sanitized observation (basename only) to ~/.veas/creative/

# 4. Detect cinematic slow-motion candidates & build speed-ramp plans
veas detect-slowmo assets/raw_clips/ --target-fps 24.0 --min-confidence 0.5 --audio-mode mute_to_music --filtergraph --output .veas/context/creative/slowmo.json
# Options:
#   --target-fps FLOAT                                   Target timeline FPS (default: 24.0)
#   --min-confidence FLOAT                               Minimum slow-motion candidate score (default: 0.5)
#   --audio-mode [mute_to_music|pitch_preserve|ambient_dip]
#                                                        Audio handling during slow-motion segments (default: mute_to_music)
#   --json                                               Emit raw SlowMotionPlan JSON to stdout
#   --filtergraph                                        Print FFmpeg filtergraph previews
#   --output, -o PATH                                    Optional file path to write SlowMotionPlan JSON
#   --task-id, -t TEXT                                   Task ID (default: VEAS-02)

# 5. Build a 5-act narrative storyline from raw clips and a music track (or --audio-query)
veas build-storyline --clips assets/raw_clips/ --music assets/soundtrack.mp3 --theme cinematic --output .veas/context/creative/storyline.json --edl-out .veas/context/edls/storyline.edl.json
# Options:
#   --clips PATH                 Video clip file or directory path (required, repeatable)
#   --music, -m PATH             Path to music track (optional if --audio-query is provided)
#   --audio-query TEXT           Trending audio search query or URL
#   --cc0-only                   Restrict audio discovery to Openverse CC0/PDM
#   --cookies-from-browser TEXT  Browser for yt-dlp cookies
#   --theme TEXT                 Narrative theme (default: cinematic)
#   --target-duration FLOAT      Optional target duration in seconds
#   --json                       Emit raw StorylinePlan JSON to stdout
#   --output, -o PATH            Optional file path to write StorylinePlan JSON
#   --edl-out PATH               Optional file path to write compiled TimelineEDL JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-02)

# 6. Plan opt-in beat-aware xfade/acrossfade transitions across video clips
veas plan-transitions assets/clip1.mp4 assets/clip2.mp4 --enabled --editorial auto --backend auto --preset dissolve --duration 0.5 --sfx --sfx-preset whoosh_soft --output .veas/context/creative/transitions.json
# Options:
#   --enabled / --disabled       Opt-in gate for transitions (default: disabled)
#   --editorial [auto|uniform]   Editorial cut-boundary mode: uniform transitions or auto editorial classification (default: uniform)
#   --backend [auto|ffmpeg|moderngl|opencv]
#                                Transition synthesis backend: Tier A FFmpeg or optional Tier B ModernGL/OpenCV (default: auto)
#   --preset TEXT                Curated xfade preset name (default: dissolve; 18 presets including flare_leak & gl-transitions)
#   --duration FLOAT             Optional transition duration in seconds
#   --beats PATH                 Optional JSON file with beat timestamps
#   --sfx / --no-sfx             Opt-in transition SFX synthesis/mixing (default: no-sfx)
#   --sfx-preset [none|whoosh_soft|whoosh_whip|riser|impact_sub|flare_shimmer]
#                                Optional transition SFX preset
#   --sfx-path PATH              Optional local SFX audio file
#   --sfx-gain-db FLOAT          Transition SFX gain in dB (default: -6.0)
#   --flare-asset PATH           Optional light-leak overlay clip for flare_leak
#   --json                       Emit raw TransitionPlan JSON to stdout
#   --output, -o PATH            Optional file path to write TransitionPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-03)

# 6a. Classify cut boundaries into hard cuts, J/L split-edits, and stylized transitions
veas decide-transitions assets/clip1.mp4 assets/clip2.mp4 --enabled --editorial auto --backend auto --beats .veas/context/creative/beats.json --output .veas/context/creative/editorial_transitions.json
# Options:
#   --enabled / --disabled       Opt-in gate for editorial transitions (default: disabled)
#   --editorial [auto|uniform]   Editorial cut-boundary mode (default: auto)
#   --backend [auto|ffmpeg|moderngl|opencv]
#                                Transition synthesis backend (default: auto)
#   --beats PATH                 Optional JSON file with beat timestamps/energies
#   --scene-deltas PATH          Optional JSON file with per-boundary scene deltas
#   --speech PATH                Optional JSON file with speech [start, end] intervals
#   --sfx / --no-sfx             Opt-in transition SFX synthesis/mixing (default: no-sfx)
#   --sfx-preset [none|whoosh_soft|whoosh_whip|riser|impact_sub|flare_shimmer]
#                                Optional transition SFX preset
#   --sfx-path PATH              Optional local SFX audio file
#   --sfx-gain-db FLOAT          Transition SFX gain in dB (default: -6.0)
#   --flare-asset PATH           Optional light-leak overlay clip
#   --json                       Emit raw TransitionPlan JSON to stdout
#   --output, -o PATH            Optional file path to write TransitionPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-04)

# 6b. Download and cache a CC0/PDM transition sound effect from Openverse
veas fetch-sfx "whoosh transition" --cache-dir .veas/sfx_cache
# Options:
#   --cache-dir PATH             Cache directory for downloaded CC0/PDM SFX (default: .veas/sfx_cache)
#   --json                       Emit result metadata as JSON

# 7. Plan opt-in pure-FFmpeg visual finishing and motion effects
veas plan-effects --effect film_grain --effect vignette --intensity 0.5 --output .veas/context/creative/effects.json
# Options:
#   --effect, -e TEXT            Effect preset name (repeatable)
#   --enabled / --disabled       Opt-in gate (auto-enabled if --effect is passed)
#   --intensity FLOAT            Default effect intensity [0.0-1.0] (default: 0.5)
#   --beats PATH                 Optional JSON file with beat timestamps
#   --json                       Emit raw EffectsPlan JSON to stdout
#   --output, -o PATH            Optional file path to write EffectsPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-03)

# 8. Conditionally analyze aspect ratio and subject focus for smart reframing
veas analyze-crop assets/raw_take.mp4 --target-ar 9:16 --tolerance 0.02 --sample-fps 2.0 --output .veas/context/creative/crop.json
# Options:
#   --target-ar TEXT             Target aspect ratio (e.g. 9:16, 4:5, 1:1, 16:9) (default: 9:16)
#   --tolerance FLOAT            Relative aspect-ratio tolerance (default: 0.02)
#   --sample-fps FLOAT           Frame sampling rate in FPS (default: 2.0)
#   --json                       Emit raw CropAnalysisResult JSON to stdout
#   --output, -o PATH            Optional file path to write CropAnalysisResult JSON

# 9. Plan opt-in still-photo Ken Burns animation and aspect-ratio framing
veas plan-photos assets/photo1.jpg assets/photo2.png --motion zoom_in --framing blur_pillarbox --duration 4.0 --output .veas/context/creative/photos.json
# Options:
#   --enabled / --disabled       Opt-in gate (auto-enabled when photo paths are passed)
#   --motion [zoom_in|zoom_out|pan_left|pan_right|static_clean]
#                                Ken Burns / motion preset (default: zoom_in)
#   --framing [blur_pillarbox|crop_fill]
#                                Aspect-ratio framing mode (default: blur_pillarbox)
#   --duration FLOAT             Default duration per photo in seconds (default: 4.0)
#   --beats PATH                 Optional JSON file with beat timestamps
#   --bpm FLOAT                  Optional BPM for beat-aligned durations
#   --width INTEGER              Target video width (even, default: 1920)
#   --height INTEGER             Target video height (even, default: 1080)
#   --fps FLOAT                  Target frame rate (default: 30.0)
#   --json                       Emit raw PhotoPlan JSON to stdout
#   --output, -o PATH            Optional file path to write PhotoPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-04)

# 10. Plan opt-in PiP, watermark, timed lower-third, and blend-mode overlays
veas plan-overlays --pip assets/cam.mp4 --watermark assets/logo.png --lower-third "Host Name" --blend-fx assets/flare.mp4 --position bottom_right --opacity 0.9 --output .veas/context/creative/overlays.json
# Options:
#   --enabled / --disabled       Opt-in gate (auto-enabled if any overlay is passed)
#   --pip PATH                   Picture-in-Picture overlay media path (repeatable)
#   --watermark, --logo PATH     Watermark/logo image path (repeatable)
#   --lower-third TEXT           Lower-third text caption (repeatable)
#   --blend-fx PATH              Blend-mode texture/light-leak media path (repeatable)
#   --position [top_left|top_right|bottom_left|bottom_right|center]
#                                Overlay position (default: bottom_right)
#   --opacity FLOAT              Overlay opacity (default: 1.0)
#   --blend-mode [screen|overlay|lighten|add|multiply]
#                                Blend mode for blend-fx overlays (default: screen)
#   --start FLOAT                Overlay start time in seconds (default: 0.0)
#   --end FLOAT                  Optional overlay end time in seconds
#   --json                       Emit raw OverlayPlan JSON to stdout
#   --output, -o PATH            Optional file path to write OverlayPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-04)

# 11. Build a ProductionMasterPlan and run pre-delivery quality gates
veas master-plan --preset social_1080p --sharpen --cas --output .veas/context/creative/master.json
# Options:
#   --profile, --preset [social_1080p|social_reel_punchy|web_4k|cinema_master|prores_hq]
#                                Mastering output preset (default: social_1080p)
#   --lufs FLOAT                 Override target integrated loudness (LUFS)
#   --sharpen / --no-sharpen     Enable or disable sharpening (default: sharpen)
#   --cas / --unsharp            Use CAS or unsharp sharpening filter (default: cas)
#   --width INTEGER              Target video width (default: 1920)
#   --height INTEGER             Target video height (default: 1080)
#   --fps FLOAT                  Target frame rate (default: 30.0)
#   --json                       Emit raw ProductionMasterPlan JSON to stdout
#   --output, -o PATH            Optional file path to write ProductionMasterPlan JSON
#   --task-id, -t TEXT           Task ID (default: VEAS-04)

# 12. Manage Creative Trend & Style Memory (show, rebuild, reset)
veas trends show [--json] [--global]
veas trends rebuild [--alpha 0.25] [--global]
veas trends reset [--hard] [--global]

# 13. Manage OSS & personal-use multilingual fonts (Malayalam, Hindi, Latin)
veas fonts list [--script ml|hi|en|multi] [--fonts-dir PATH] [--json]
veas fonts fetch "Noto Sans Malayalam" [--fonts-dir PATH] [--json]
veas fonts scan-personal [--fonts-dir PATH] [--json]

# 14. Manage OSS, personal-use, and synthesized 3D LUTs (.cube/.3dl)
veas luts list [--category film_stock|filmic_tone|log_to_rec709|mood|personal] [--luts-dir PATH] [--json]
veas luts fetch <name> [--luts-dir PATH] [--json]
veas luts generate-moods [--luts-dir PATH] [--overwrite] [--json]
veas luts scan-personal [--luts-dir PATH] [--json]

# 15. Extract a TextStyleProfile (and optional RGBA PNG cutout) from a reference frame
veas analyze-text-style assets/reference.mp4 --timestamp 2.5 --bbox 100,200,400,80 --cutout-out .veas/cache/text_cutout.png --json

# 16. Compile Look 01 16-bit tetrahedral S-Log3 grading filtergraph or plan a beat-sync 9:16 reel
veas look01-grade assets/slog3_clip.mp4 --lut-variant 65 --source-profile slog3 --json
veas look01-reel assets/clip1.mp4 assets/clip2.mp4 --audio-query "upbeat synthwave" --profile social_reel_punchy --output-dir dist

# 17. Discover and cache trending or CC0/PDM audio tracks
veas discover-audio "upbeat electronic" [--cc0-only] [--allow-instagram-api] [--cookies-from-browser chrome] [--json]

# 18. Assemble complete video project with natural language prompt
veas assemble "Create a tutorial cut: remove dead air, sync studio mic, apply filmic grade, export 16:9 and 9:16" --apply-trends --learn-trends --audio-query "ambient tech"

# 19. Run standalone Quality Control Quartet audit
veas qc dist/master.mp4

# 20. Check workspace workflow status
veas status
```

### Fast Single-Turn Mode (`veas-lite`)
```powershell
# Cut video segment losslessly
veas-lite cut --in 12.5 --out 45.0 assets/raw.mp4 -o dist/cut.mp4

# Synchronize camera video with external studio audio
veas-lite sync assets/camera.mp4 assets/studio_mic.wav -o dist/synced.mp4

# Burn styled subtitles from transcript (with optional custom fonts directory)
veas-lite caption assets/video.mp4 assets/transcript.json --fonts-dir .veas/fonts/oss -o dist/captioned.mp4

# Apply dynamic sidechain ducking (music drops under dialogue)
veas-lite duck assets/dialogue.wav assets/music.mp3 -o dist/mixed.wav
```

---

## Running Tests

VEAS includes a comprehensive **384-test suite** across 33 test modules covering all architectural layers:

```powershell
# Run full test suite with coverage
pytest tests/ -v --cov=veas --cov-report=term-missing

# Run code style & formatting checks
ruff check .
ruff format --check .
```
