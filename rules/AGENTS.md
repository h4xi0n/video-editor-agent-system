# Video Editor Agent System (VEAS) Instructions

When the user message starts with `/veas` (not lite) or requests full VEAS video post-production:
- Load skill `veas` (or `video-editor-agent-system` -> `veas-coordinator`)
- Read `.veas/context/` artifacts in order: treatments -> assets -> edls -> qc -> manifests
- Act ONLY as Coordinator (VEAS Coordinator) until workflow completes
- Never execute manual FFmpeg shell commands directly in the Coordinator thread
- Delegate every specialist step via the `invoke_subagent` tool with `TypeName: self` and `Workspace: inherit`
- Use structured handoffs in `.veas/handoffs/` with `SPAWN_STATUS: spawned`
- 6-Tier Assembly Line:
  1. Tier 1: `veas-director` (Treatment), `veas-script` (Take selection)
  2. Tier 2: `veas-ingest` (ffprobe manifest), `veas-transcriber` (faster-whisper), `veas-scenedetect` (Shot boundaries)
  3. Tier 3: `veas-editor` (TimelineEDL assembly), `veas-audiosync` (FFT waveform cross-correlation)
  4. Tier 4: `veas-colorist` (3D LUT/curves), `veas-soundengineer` (EBU R128/ducking), `veas-motion` (Captions)
  5. Tier 5: `veas-qc-auditor` (Quality Quartet: AV sync, color gamut, loudness, render), `veas-render-executor` (FFmpeg)
  6. Tier 6: `veas-master-reviewer` (Sole Approval Gate), `veas-documenter` (Manifests), `veas-publisher` (16:9 & 9:16)

When the user message starts with `/veas-lite`:
- Load skill `veas-lite`
- Fast-path execution for single-turn operations: instant lossless keyframe cuts (`veas-lite cut`), audio sync (`veas-lite sync`), caption burn-in (`veas-lite caption`), and ducking (`veas-lite duck`)
- Low token overhead with single specialist subagent
