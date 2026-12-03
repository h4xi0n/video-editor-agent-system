<div align="center">

<img src="docs/images/veas-hero.jpg" alt="VEAS — Video Editor Agent System" width="100%" />

# Video Editor Agent System (VEAS)

**An autonomous, 100% local, prompt-driven multi-agent post-production engineering framework.**

[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FFmpeg: 5.0+](https://img.shields.io/badge/FFmpeg-5.0%2B-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![Pydantic: v2](https://img.shields.io/badge/Pydantic-v2-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![License: Proprietary (All Rights Reserved)](https://img.shields.io/badge/License-Proprietary%20%28All%20Rights%20Reserved%29-red?style=for-the-badge)](LICENSE)
[![Tests: 400 passing](https://img.shields.io/badge/Tests-400%20passing-2ea44f?style=for-the-badge&logo=pytest&logoColor=white)](#running-tests)

*Decoupling **creative intent** (narrative pacing, tone, and editorial direction) from **mechanical execution** (FFmpeg filtergraphs, sample-clock drift sync, 3D LUT color transforms, audio ducking, and broadcast QC).*

[Why VEAS?](#-why-veas) • [6-Tier Pipeline](#-6-tier-post-production-pipeline) • [Quick Start](#-quick-start) • [CLI Reference](#-full-cli-reference) • [Optional Extras](#-optional-extras) • [AI Agent Adapters](#-universal-ai-agent-compatibility)

</div>

---

## ✨ Why VEAS?

Modeled on the deterministic 6-tier architecture of the Multi-Agent System (MAS), VEAS replaces fragile ad-hoc FFmpeg scripts with typed Pydantic v2 contracts, zero-token deterministic routing, and automated broadcast quality gates.

| Guarantee | What It Means in Practice |
| :--- | :--- |
| 🔒 **100% Local & Air-Gapped** | Zero SaaS APIs or cloud rendering fees. Everything runs locally on host CPU/GPU (`faster-whisper`, `FFmpeg`/`FFprobe`, NumPy, SciPy). |
| 🧠 **Out-of-Core Memory Safety** | Python never loads uncompressed 4K video frames into RAM. Audio PCM streams directly from FFmpeg pipes into compact NumPy arrays ($16\text{ kHz}$ mono $\approx 32\text{ kB/s}$). |
| ⚡ **Lossless + Frame-Accurate Hybrid** | Pure keyframe cuts execute via `-c copy` in $< 2.0\text{s}$ with zero generational loss; transitions, color grading, ducking, and subtitles compile into single-pass `-filter_complex` graphs. |
| 🪟 **Windows-Safe Path Sanitization** | Automatically escapes drive colons (`C\:/path/to/lut.cube`), normalizes slashes, and offloads $> 4,000$-character filtergraphs via `-filter_complex_script`. |
| 🎯 **Zero-Token Deterministic Routing** | `veas-coordinator` dispatches specialists using boolean predicates on `HandoffBrief` (`AUDIO_SYNC`, `COLOR_GRADE`, `LITE_MODE`, `LOOK01_REEL`, etc.) — no LLM round-trips between pipeline steps. |
| 🛡️ **Quality Control Quartet + Transition Audio QC** | Automatically audits AV sync skew ($|\Delta t| \le 20\text{ ms}$), gamut clipping ($\le 0.5\%$), loudness ($-14\text{ LUFS} \pm 0.5$), `moov` atom placement, and Earshot-style SFX peak-to-midpoint sync ($\le 40\text{ ms}$, $0$ collisions, $\le -1.0\text{ dBTP}$). |

---

## 🏗️ 6-Tier Post-Production Pipeline

<div align="center">
  <img src="docs/images/veas-pipeline.jpg" alt="VEAS 6-Tier Post-Production Pipeline" width="100%" />
</div>

<br />

```mermaid
flowchart TD
    U(["User Prompt / CLI<br/>(veas · veas-lite · Agent Skills)"]) --> T0

    subgraph T0["Tier 0 · Deterministic Router"]
        C["veas-coordinator<br/>Zero-token predicates · .veas/ state machine"]
    end

    T0 --> T1
    T0 --> T2

    subgraph T1["Tier 1 · Creative Strategy"]
        D["veas-director<br/>(Narrative Arc & Tone)"]
        ST["veas-storyteller<br/>(5-Act StorylineEngine)"]
        SC["veas-script<br/>(Take & Script Match)"]
    end

    subgraph T2["Tier 2 · Multimodal Intelligence"]
        IN["veas-ingest<br/>(ffprobe Manifests)"]
        TR["veas-transcriber<br/>(faster-whisper)"]
        SD["veas-scenedetect<br/>(Shot Boundaries)"]
    end

    T1 --> T3
    T2 --> T3

    subgraph T3["Tier 3 · Assembly & Synchronization"]
        AS["veas-audiosync (FFT Δt)"]
        ED["veas-editor (TimelineEDL)"]
        SM["veas-slowmo-master"]
        TD["veas-transition-decider"]
        TRN["veas-transitions (18 presets)"]
        PA["veas-photo-animator"]
    end

    T3 --> T4

    subgraph T4["Tier 4 · Aesthetic Finishing"]
        CO["veas-colorist (3D LUT / Rec.709)"]
        SE["veas-soundengineer (EBU R128)"]
        MO["veas-motion (ASS Subtitles)"]
        EF["veas-effects (8 FFmpeg FX)"]
        OV["veas-overlay (PiP / Blend / rembg)"]
        CA["veas-crop-analyzer (9:16 / 4:5 / 1:1)"]
    end

    T4 --> T5

    subgraph T5["Tier 5 · Quality Control & Render"]
        PM["veas-production-master"]
        QC["veas-qc-auditor (Quality Quartet + Transition Audio)"]
        RE["veas-render-executor (Hardware FFmpeg)"]
    end

    T5 --> T6

    subgraph T6["Tier 6 · Governance & Delivery"]
        MR["veas-master-reviewer (Step 0–0o Gates)"]
        DO["veas-documenter (RenderManifest + SHA-256)"]
        PU["veas-publisher (16:9 Master & 9:16 Reels)"]
    end
```

<details>
<summary><strong>📋 View Full 6-Tier Agent Taxonomy (24 Specialists + Fast Path)</strong></summary>

<br />

| Tier | Agent | Role & Contract |
| :--- | :--- | :--- |
| **Tier 0** | `veas-coordinator` | Evaluates zero-token routing predicates (`AUDIO_SYNC`, `COLOR_GRADE`, `LITE_MODE`) and dispatches specialists. |
| **Tier 1** | `veas-director` | Defines narrative arc, pacing directives, emotional tone, and scene boundaries. |
| **Tier 1** | `veas-storyteller` | Synthesizes 5-act narrative storylines (`Hook → Setup → Rising Action → Climax → Resolution`) from raw clips and music tracks (`StorylineEngine`). |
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
| **Tier 4** | `veas-soundengineer` | Balances audio dialogue, applies sidechain ducking (`-14 dB`), and masters to EBU R128 (`-14 LUFS`). |
| **Tier 4** | `veas-motion` | Generates word-highlighted ASS subtitles and graphic overlays. |
| **Tier 4** | `veas-effects` | Applies opt-in pure-FFmpeg visual finishing and motion effects (`EffectsEngine`). |
| **Tier 4** | `veas-overlay` | Composites opt-in Picture-in-Picture, watermarks, timed lower-thirds, and blend-mode overlays (`OverlayEngine`). |
| **Tier 4** | `veas-crop-analyzer` | Conditionally analyzes aspect ratios (`16:9` → `9:16`, `4:5`, `1:1`) with face/motion/edge-saliency focus detection (`CropAnalyzer`). |
| **Tier 5** | `veas-production-master` | Builds broadcast/cinema mastering plans (BT.709, `highpass` + `loudnorm` + `alimiter`) and runs `audit_edl()` quality gates (`ProductionMaster`). |
| **Tier 5** | `veas-qc-auditor` | Dispatches the **Quality Quartet** (`avsync`, `color`, `loudness`, `render`) plus optional Earshot-style `transition_audio` QC to verify broadcast readiness. |
| **Tier 5** | `veas-render-executor` | Compiles optimized FFmpeg filtergraphs and streams hardware-accelerated transcoding. |
| **Tier 6** | `veas-master-reviewer` | Enforces Step 0–0o review gates; verifies QC audit reports before final signoff. |
| **Tier 6** | `veas-documenter` | Generates immutable `RenderManifest` JSON files with SHA-256 asset checksums and changelogs. |
| **Tier 6** | `veas-publisher` | Produces release packages, master 16:9 renders, and 9:16 vertical social reframes. |
| **Fast** | `veas-lite` | Sub-turn single-command pipeline for instant cuts, quick audio sync, captions, and ducking. |

</details>

---

## 🚀 Quick Start

### Prerequisites
- **Python** `3.11` or `3.12`
- **FFmpeg** `v5.0+` on `PATH` (`ffmpeg` & `ffprobe`)
- **uv** (recommended fast Python package manager)

### 1. Install (Zero-Clone Recommended)

Install `veas` globally without cloning the repository using `uv` or `pipx`, then copy the bundled IDE plugins/skills and verify your environment:

```powershell
# Install VEAS CLI globally from GitHub (until PyPI release is published)
uv tool install git+https://github.com/h4xi0n/video-editor-agent-system.git
# Or from PyPI (once published):
# uv tool install veas
# Or with pipx:
# pipx install veas
# Or include optional capability extras:
# uv tool install "veas[ai,scenes,creative]"

# Install bundled skills & IDE adapters (copies files atomically; no symlinks/junctions)
veas plugin install --target all
# Or target a specific IDE (antigravity, cursor, claude, codex, windsurf, copilot)
veas plugin install --target antigravity
veas plugin install --target cursor --workspace "C:\path\to\project" --force

# Verify Python, FFmpeg/FFprobe, installed extras, and IDE plugin targets
veas doctor
# Or emit machine-readable JSON:
veas doctor --json

# Cleanly remove VEAS-managed plugin files
veas plugin uninstall --target antigravity
```

<details>
<summary><strong>Alternative: Thin Transition Wrappers (<code>install.ps1</code> / <code>install.sh</code>) &amp; Editable Dev Install</strong></summary>

`install.ps1` and `install.sh` are thin transition wrappers that ensure `uv` is installed, install `veas` (`uv pip install -e ".[dev]"` when run inside a cloned repo, or `uv tool install --upgrade veas` otherwise), and delegate to `veas plugin install` + `veas doctor` (without mutating `~/.gemini/config/config.json` or creating directory junctions).

<table>
<tr>
<th>Windows (PowerShell)</th>
<th>Linux / macOS (Bash)</th>
</tr>
<tr>
<td>

```powershell
git clone https://github.com/h4xi0n/video-editor-agent-system.git
cd video-editor-agent-system
.\install.ps1

# Target a specific agent IDE or workspace:
.\install.ps1 -Target claude
.\install.ps1 -Target cursor -Workspace "C:\path\to\project" -Force
```

</td>
<td>

```bash
git clone https://github.com/h4xi0n/video-editor-agent-system.git
cd video-editor-agent-system
chmod +x install.sh
./install.sh

# Target a specific agent IDE or workspace:
./install.sh --target codex
./install.sh --target cursor --workspace /path/to/project --force
```

</td>
</tr>
</table>

</details>

### 2. Fast Single-Turn Operations (`veas-lite`)

Need an instant edit without running the full 6-tier pipeline?

```powershell
# Lossless keyframe cut (< 2s)
veas-lite cut --in 12.5 --out 45.0 assets/raw.mp4 -o dist/cut.mp4

# Sync camera video with external studio mic via FFT cross-correlation
veas-lite sync assets/camera.mp4 assets/studio_mic.wav -o dist/synced.mp4

# Burn word-level styled subtitles (supports custom multilingual fonts)
veas-lite caption assets/video.mp4 assets/transcript.json --fonts-dir .veas/fonts/oss -o dist/captioned.mp4

# Sidechain duck music under dialogue
veas-lite duck assets/dialogue.wav assets/music.mp3 -o dist/mixed.wav
```

### 3. Look 01 S-Log3 Grading & Beat-Sync Reels (`veas`)

```powershell
# Initialize .veas/ workspace
veas init

# Compile Look 01 16-bit rgb48le tetrahedral S-Log3 LUT grade
veas look01-grade assets/slog3_clip.mp4 --lut-variant 65 --source-profile slog3 --json

# Plan & version a 9:16 beat-sync reel (social_reel_punchy at -8.0 LUFS)
veas look01-reel assets/clip1.mp4 assets/clip2.mp4 --audio-query "upbeat synthwave" --profile social_reel_punchy --output-dir dist

# Or run full natural-language 6-tier assembly with trend memory
veas assemble "Create a tutorial cut: remove dead air, sync studio mic, apply filmic grade, export 16:9 and 9:16" --apply-trends --learn-trends --audio-query "ambient tech"
```

---

## 📖 Full CLI Reference

<details>
<summary><strong>Click to expand all 25 <code>veas</code> commands and 4 <code>veas-lite</code> commands</strong></summary>

<br />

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

# 21. Check Python, FFmpeg/FFprobe, installed extras, and IDE plugin targets
veas doctor [--json]

# 22. Install or uninstall bundled VEAS IDE plugins & skills (zero-clone)
veas plugin install [--target antigravity|cursor|claude|codex|windsurf|copilot|all] [--workspace PATH] [--force]
veas plugin uninstall [--target antigravity|cursor|claude|codex|windsurf|copilot|all] [--workspace PATH]
```

### Fast Single-Turn Mode (`veas-lite`)

```powershell
veas-lite cut --in 12.5 --out 45.0 assets/raw.mp4 -o dist/cut.mp4
veas-lite sync assets/camera.mp4 assets/studio_mic.wav -o dist/synced.mp4
veas-lite caption assets/video.mp4 assets/transcript.json --fonts-dir .veas/fonts/oss -o dist/captioned.mp4
veas-lite duck assets/dialogue.wav assets/music.mp3 -o dist/mixed.wav
```

</details>

---

## 🧩 Optional Extras

<details>
<summary><strong>Click to expand all 10 modular <code>pip install -e ".[extra]"</code> capability groups</strong></summary>

<br />

Install only the capability groups your workflow needs:

| Extra | Packages | Capability |
| :--- | :--- | :--- |
| `ai` | `faster-whisper>=1.0.0` | Local word-level speech transcription |
| `scenes` | `scenedetect>=0.6.0` | Content-aware visual shot detection |
| `creative` | `scenedetect[opencv]`, `librosa`, `scikit-image`, `scikit-learn` | Reference analysis, beat-synced pacing, style transfer & trend clustering |
| `gpu` | `moderngl>=5.10.0` | Tier B headless GLSL transition shaders + bundled MIT `gl-transitions` |
| `fonts` | `skia-python>=87.5`, `pillow>=10.0.0` | Multilingual & Indic (`ml`/`hi`) RGBA PNG text rendering |
| `color` | `colour-science>=0.4.4`, `pillow-lut>=1.0.1` | Color science & 3D `.cube` LUT synthesis |
| `segmentation` | `rembg>=2.0.50`, `pillow>=10.0.0` | Subject cut-out overlays & background segmentation |
| `audio` | `yt-dlp`, `ytmusicapi`, `shazamio` | Trending audio discovery & acoustic identification |
| `social` | `instagrapi>=2.1.0` | Opt-in Instagram trending audio lookup |
| `dev` | `pytest>=8.0.0`, `pytest-cov>=5.0.0`, `ruff>=0.4.0` | Test suite & linting |

```bash
pip install -e ".[ai,scenes,creative]"
```

</details>

---

## 🎨 Creative Intelligence Modules (`veas/creative/`)

<details>
<summary><strong>Click to expand Creative Intelligence architecture & 8 Cinematic Mood Profiles</strong></summary>

<br />

Supplying a reference clip allows VEAS to extract visual rhythm, acoustic cadence, color language, and motion grammar into deterministic Pydantic v2 profiles (`veas/models/creative.py`):

- **`ReferenceAnalyzer`** (`veas/creative/reference_analyzer.py`): Extracts shot boundaries, k-means dominant color palettes (hex + CIELAB), `librosa` audio fingerprints (BPM, beat onsets, spectral centroid, ZCR, energy envelope, tempo stability), FFmpeg `mestimate` motion profiles (`static`, `gentle`, `dynamic`, `frantic`), and reference text styles/cutouts (`extract_text_style`, `extract_text_cutout`) into a `ReferenceAnalysis`.
- **`PacingEngine`** (`veas/creative/pacing_engine.py`): Generates a beat-aligned `PacingMap` with `PacingSegment` cut points and normalized energy levels from a `ReferenceAnalysis`.
- **`StyleTransfer`** (`veas/creative/style_transfer.py`): Derives a `ColorGradeProfile` (matching one of 8 cinematic mood profiles and resolving synthesized 33³ `.cube` LUTs via `resolve_mood_lut`) and a `SubtitleStyleProfile` (`word-reveal`, `fade`, `kinetic-bounce`, `typewriter`, or `none`) with optional trend-profile blending.
- **Creative Trend & Style Memory (`TrendLearner`)** (`veas/creative/trend_learner.py`): Two-layer local store (`.veas/creative/observations.jsonl` + atomic `style_memory.json`, plus opt-in `--global` `~/.veas/creative/`) with QC/feedback weighting (`PASS=1.2`, `WARNING=0.6`, `FAIL=0.0`), EMA centroids, `TrendDelta`, `GaussianMixture`/NumPy `StyleArchetype` clustering, and auto-updating sanitized skill sidecars (`skills/{veas-director,veas}/references/learned_trends.md`).
- **Multilingual Fonts & Indic PNG Text Renderer (`FontManager`, `TextRenderer`)** (`veas/creative/font_manager.py`, `veas/creative/text_renderer.py`, `veas/creative/data/font_catalog.yaml`): On-demand license-aware catalog of 17 `OFL-1.1` font families (with Malayalam `ml` & Hindi `hi` support) cached in `.veas/fonts/oss/` plus a `.veas/fonts/personal/` `PERSONAL_USE_ONLY` slot, paired with `skia-python`/`Pillow+raqm` RGBA PNG text rendering (`.veas/cache/text_overlays/`) and `:fontsdir=` libass integration.
- **License-Aware 3D LUT Pipeline & Look 01 S-Log3 Grading (`LutManager`)** (`veas/creative/lut_manager.py`, `veas/creative/data/lut_catalog.yaml`, `veas/creative/luts/`): Two-tier catalog of 6 vetted `MIT`/`BSD-3-Clause` `.cube` LUTs fetched on-demand to `.veas/luts/oss/` with traversal/header/SHA-256 verification, a `.veas/luts/personal/` `PERSONAL_USE_ONLY` slot, pure-NumPy 33³ `.cube` mood synthesis (`.veas/luts/generated/`), and bundled `Look01_TealOrange_Master_SLog3_65.cube` / `_33.cube` compiled with 16-bit `rgb48le` tetrahedral `lut3d` and 480-frame chunked encoding (`execute_chunked_encode` in `veas/engine/runner.py`).
- **Trending Audio Discovery (`AudioDiscoveryService`)** (`veas/creative/audio_discovery.py`): Tiered audio discovery and caching (`.veas/audio_cache/`) supporting `ytmusicapi` + `yt-dlp`, opt-in `[social]` `instagrapi`, `OpenverseSfxClient(category="music")` CC0/PDM fallback, optional `shazamio` identification, `ffprobe` validation, and `commercial_reference_only` license warnings.
- **`creative_director_ext`** (`veas/creative/creative_director_ext.py`): `SHOT_TYPE_SEQUENCES`, `EMOTIONAL_ARC_PROMPTS`, `CINEMATOGRAPHIC_PRINCIPLES`, `build_director_prompt()`, and `build_shot_rhythm_instruction()`.
- **Slow-Motion Master (`veas-slowmo-master` / `SlowMoMaster`)** (`veas/creative/slowmo_master.py`): Detects slow-motion candidates via FPS headroom, motion-burst, 30p-in-60p duplicate-frame detection, and stability scoring; builds 3-phase cubic ease-in/out speed-ramps (`ramp_in`, `slowmo_hold`, `ramp_out`) or `constant` holds; selects native HFR `setpts` vs. `minterpolate` optical flow; supports `mute_to_music`, `pitch_preserve`, and `ambient_dip`.
- **Storyline Architect (`veas-storyteller` / `StorylineEngine`)** (`veas/creative/storyline_engine.py`): Profiles raw clips (motion, CIELAB palette, stability, `shot_role`: `establishing`, `action`, `detail`, `atmospheric`) and analyzes music tracks (BPM, beat grid, 20–150 Hz SciPy kick-band energy via `analyze_kick_band`, drop timestamp) to synthesize a 5-act `StorylinePlan` & `TimelineEDL`.
- **Editorial Transition Decider (`veas-transition-decider` / `TransitionDecider`)** (`veas/creative/transition_decider.py`): Zero-token deterministic cut-boundary classifier assigning `hard_cut` (preserving `STREAM_COPY`), `j_cut`/`l_cut` split-edits (`0.5–1.5s`), or stylized `transition` directives under `--enabled/--disabled`, plus `beat_sync_reel` editorial grammar (`strip_transition`, `wheel_portal`, forbidden-preset validation).
- **Cinematic Transitions & Tiered Backends (`TransitionsEngine`, `ModernGLTransitionRenderer`, `OpenCVFlowTransitionRenderer`)** (`veas/creative/transitions_engine.py`, `veas/creative/transition_backends.py`, `veas/creative/shaders/`): 18 curated `TRANSITION_PRESETS` across Tier A FFmpeg (`ffmpeg_xfade`, `ffmpeg_custom`, `acrossfade` + `apad`) and optional Tier B headless GPU GLSL (`moderngl_glsl` with bundled MIT `gl-transitions`) and OpenCV Farneback optical flow (`opencv_flow`), with deterministic fallback to Tier A.
- **Procedural Transition SFX & Openverse Cache (`SfxEngine`, `OpenverseSfxClient`)** (`veas/creative/sfx_engine.py`, `veas/creative/sfx_fetcher.py`, `veas/engine/qc/transition_audio.py`): Synthesizes 100% offline FFmpeg `lavfi` SFX (`whoosh_soft`, `whoosh_whip`, `riser`, `impact_sub`, `flare_shimmer`) with frame-exact peak-to-midpoint alignment (`loudnorm` `TP=-1.0`), explicit `veas fetch-sfx` CC0/PDM caching, and Earshot-style `audit_transition_audio` QC.
- **Cinematic Effects (`EffectsEngine`)** (`veas/creative/effects_engine.py`): 8 pure-FFmpeg presets (`film_grain`, `vignette`, `halation_glow`, `cinemascope`, `chromatic_aberration`, `ken_burns`, `beat_flash`, `handheld_micro`).
- **Smart Crop (`CropAnalyzer`)** (`veas/creative/crop_analyzer.py`): Conditional aspect-ratio cropping (`|src_ar - dst_ar| / dst_ar > tolerance`) with face/motion/edge-saliency focus detection.
- **Photo-to-Video Animator (`PhotoToVideoEngine`)** (`veas/creative/photo_engine.py`): 5 Ken Burns presets (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `static_clean`), `blur_pillarbox` vs. `crop_fill`, and beat-aligned durations.
- **Overlay Engine (`OverlayEngine`)** (`veas/creative/overlay_engine.py`): Picture-in-Picture (`pip`), watermarks (`watermark`), timed lower-thirds (`lower_third`), blend-mode overlays (`screen`, `overlay`, `lighten`, `add`, `multiply`), PNG text overlays, and optional `[segmentation]` `rembg` subject cut-out ride-ins.
- **Production Master (`ProductionMaster`)** (`veas/creative/production_master.py`): 5 `MASTERING_PRESETS` (`social_1080p`, `social_reel_punchy`, `web_4k`, `cinema_master`, `prores_hq`), BT.709 color tagging, `highpass` + `loudnorm` + `alimiter`, optional `cas`/`unsharp`, and `audit_edl()` quality gates.

#### 8 Cinematic Mood Profiles

| Mood | LUT | Characteristics |
| :--- | :--- | :--- |
| `golden-hour` | `golden_hour.cube` | Warm, bright highlights and lifted golden midtones |
| `neon-noir` | `neon_noir.cube` | Deep cool shadows, high contrast, saturated neon highlights |
| `desaturated-drama` | `desaturated_drama.cube` | Muted saturation with elevated contrast |
| `vibrant-pop` | `vibrant_pop.cube` | High saturation and lively midtones for high-BPM edits |
| `cool-tech` | `cool_tech.cube` | Crisp blue-tinted midtones/highlights with controlled saturation |
| `warm-analog` | `warm_analog.cube` | Softened contrast with warm filmic shadows and midtones |
| `cool-blue` | `cool_blue.cube` | Cool blue cast with lower saturation |
| `neutral` | `neutral.cube` | Unmodified baseline color balance |

</details>

---

## 🤖 Universal AI Agent Compatibility

<details>
<summary><strong>Click to expand supported AI IDEs, adapters, and Project Structure</strong></summary>

<br />

VEAS bundles its IDE adapters, rules, and skills inside the Python wheel (`veas/ide_assets/`) so any major agentic IDE or CLI can orchestrate its 6-tier post-production pipeline without cloning the repository:

| AI Agent System | Adapter Files & Locations | Target (`--target` / `-Target`) |
| :--- | :--- | :--- |
| **Antigravity** | `plugin.json`, `skills/`, `rules/AGENTS.md`, `assets/logo.svg` (copied to `~/.gemini/config/plugins/video-editor-agent-system`) | `antigravity` |
| **Claude Code** | `CLAUDE.md` + `.claude-plugin/plugin.json` + `~/.claude/skills/` | `claude` |
| **Cursor** | `.cursor/rules/veas.mdc` + `.cursor/commands/` (`veas.md`, `veas-lite.md`) + `~/.cursor/skills/` | `cursor` |
| **OpenAI Codex CLI** | `AGENTS.md` + `~/.codex/skills/` | `codex` |
| **Windsurf** | `~/.codeium/windsurf/skills/` + `.windsurfrules` (copied into `--workspace` when set) | `windsurf` |
| **GitHub Copilot** | `~/.copilot/skills/` + `.github/copilot-instructions.md` (copied into `--workspace` when set) | `copilot` |
| **Cline** | `.clinerules` (copied into `--workspace` when set) | `all` (via `--workspace`) |

`veas plugin install --target <target>` copies bundled assets atomically (never symlinks or NTFS junctions), stamps `.veas-plugin-version`, and never reads or mutates `~/.gemini/config/config.json`. Existing unmanaged directories or symlinks/junctions are preserved unless `--force` is passed. Use `--target all` to install all 6 IDE targets, and `--workspace <path>` to copy workspace-level adapter files into an external project.

### Project Structure

```text
VEAS/
├── veas/
│   ├── cli/          # main.py (veas, doctor, plugin), lite.py (veas-lite)
│   ├── core/         # coordinator.py, doctor.py, plugin_assets.py, plugin_installer.py, handoff_io.py, remediation.py
│   ├── creative/     # Creative Intelligence, LUTs, GLSL shaders, SFX, Look 01
│   ├── engine/       # audio_sync.py, filtergraph.py, runner.py, qc/
│   ├── models/       # Pydantic v2 contracts (edl, handoff, manifest, probe, qc, creative, treatment, distribution)
│   └── utils/        # atomic.py, hardware.py, headroom.py, paths.py
├── skills/           # Specialist SKILL.md definitions & learned_trends sidecars
├── rules/            # Universal agent rules (AGENTS.md)
├── assets/           # Plugin logo (logo.svg)
├── docs/images/      # README visual assets
├── tests/            # Unit & integration tests (incl. test_distribution.py)
├── plugin.json       # Antigravity plugin manifest
├── install.ps1       # Windows thin transition wrapper -> uv + veas plugin install
├── install.sh        # Linux / macOS thin transition wrapper -> uv + veas plugin install
└── pyproject.toml    # Hatchling build config, wheel force-include, 10 optional extras & ruff/pytest settings
```

</details>

---

## 🧪 Running Tests

VEAS includes a comprehensive **400-test suite** across 35 test modules covering all architectural layers:

```powershell
# Run full test suite with coverage
pytest tests/ -v --cov=veas --cov-report=term-missing

# Run code style & formatting checks
ruff check .
ruff format --check .
```

---

## 📄 License

**Proprietary — All Rights Reserved.**

Copyright © 2026 h4xi0n. Use, copying, modification, distribution, sublicensing, or sale of this software without prior written permission from the copyright holder is strictly prohibited. See [LICENSE](LICENSE) for full terms.
