# Video Editor Agent System (VEAS)

[![CI](https://github.com/h4xi0n/video-editor-agent-system/actions/workflows/ci.yml/badge.svg)](https://github.com/h4xi0n/video-editor-agent-system/actions/workflows/ci.yml)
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
| **Tier 1** | `veas-script` | Matches script blocks against spoken takes, selects best takes, and identifies outtakes. |
| **Tier 2** | `veas-ingest` | Runs `ffprobe` stream discovery and generates immutable `MediaProbeManifest` JSON files. |
| **Tier 2** | `veas-transcriber` | Transcribes speech locally via `faster-whisper`, generating word-level timestamped transcripts. |
| **Tier 2** | `veas-scenedetect` | Identifies visual scene cuts and exports keyframes via content-aware shot detection. |
| **Tier 3** | `veas-audiosync` | Solves acoustic delay $\Delta t$ between scratch audio and studio mics via FFT cross-correlation. |
| **Tier 3** | `veas-editor` | Generates declarative Pydantic v2 `TimelineEDL` models, cutting dead air and assembling tracks. |
| **Tier 4** | `veas-colorist` | Injects 3D LUTs, parametric tone curves, and ensures Rec.709 broadcast legal gamut. |
| **Tier 4** | `veas-soundengineer`| Balances audio dialogue, applies sidechain ducking (-14 dB), and masters to EBU R128 (-14 LUFS). |
| **Tier 4** | `veas-motion` | Generates word-highlighted ASS subtitles and graphic overlays. |
| **Tier 5** | `veas-qc-auditor` | Dispatches the **Quality Quartet** (`avsync`, `color`, `loudness`, `render`) to verify broadcast readiness. |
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
5. **Quality Control Quartet**:
   - Automatically audits AV sync skew ($|\Delta t| \le 20\text{ ms}$), luminance gamut clipping ($\le 0.5\%$), integrated loudness ($-14\text{ LUFS} \pm 0.5$), and container MOOV atom placement.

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
```

### Linux / macOS (Bash)
```bash
git clone https://github.com/h4xi0n/video-editor-agent-system.git
cd video-editor-agent-system
chmod +x install.sh
./install.sh
```

---

## CLI Usage

### Full 6-Tier Assembly Mode (`veas`)
```powershell
# 1. Initialize VEAS workspace in current project
veas init

# 2. Inspect media container and streams
veas probe assets/raw_take.mp4

# 3. Assemble complete video project with natural language prompt
veas assemble "Create a tutorial cut: remove dead air, sync studio mic, apply filmic grade, export 16:9 and 9:16"

# 4. Run standalone Quality Control Quartet audit
veas qc dist/master.mp4

# 5. Check workspace workflow status
veas status
```

### Fast Single-Turn Mode (`veas-lite`)
```powershell
# Cut video segment losslessly
veas-lite cut --in 12.5 --out 45.0 assets/raw.mp4 -o dist/cut.mp4

# Synchronize camera video with external studio audio
veas-lite sync assets/camera.mp4 assets/studio_mic.wav -o dist/synced.mp4

# Burn styled subtitles from transcript
veas-lite caption assets/video.mp4 assets/transcript.json -o dist/captioned.mp4

# Apply dynamic sidechain ducking (music drops under dialogue)
veas-lite duck assets/dialogue.wav assets/music.mp3 -o dist/mixed.wav
```

---

## Running Tests

VEAS includes a comprehensive 58-scenario test suite covering all architectural layers:

```powershell
# Run full test suite with coverage
pytest tests/ -v --cov=veas --cov-report=term-missing

# Run code style & formatting checks
ruff check .
ruff format --check .
```
