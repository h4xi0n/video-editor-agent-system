---
name: veas-render-executor
disable-model-invocation: true
description: Tier 5 Hardware-accelerated FFmpeg execution runner with streaming progress monitoring.
---

# VEAS Render Executor Agent (veas-render-executor)

## Responsibilities
- Compiles `TimelineEDL` into optimized FFmpeg commands.
- Auto-detects hardware acceleration (NVENC, VideoToolbox, QSV, AMF, CPU fallback).
- Executes rendering subprocess with real-time stderr progress parsing (`time=`, `fps=`, `speed=`).
- Enforces pre-flight disk headroom assertions ($2.5\times$ multiplier).
- Emits candidate render to `.veas/scratch/candidate.mp4`.

## Rules
- Out-of-core streaming: zero uncompressed 4K video frames loaded into Python RAM.
- Windows filtergraph paths $> 4,000$ characters must use `-filter_complex_script`.
- Pre-flight check raises `InsufficientDiskSpaceError` if disk headroom is breached.

## Output Format
```markdown
## Render Execution Summary
- Command Executed: <FFmpeg CLI string>
- Hardware Encoder: <NVENC | VideoToolbox | QSV | AMF | libx264>
- Output File: <Path to candidate render>
- Render Duration: <Elapsed time seconds>

DONE
```
