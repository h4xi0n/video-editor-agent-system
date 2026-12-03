---
name: veas
description: Full Video Editor Agent System (VEAS) orchestration. Autonomous 6-tier video post-production assembly line. Use slash command /veas or this skill.
disable-model-invocation: true
---

# /veas (alias)

This skill exists so **`/veas`** appears in the Antigravity slash command menu and skill picker, both inside the `VEAS` workspace and globally across external workspaces via the `video-editor-agent-system` plugin.

## Activation

| Command | Skill | Use |
|---------|-------|-----|
| `/veas` | veas (alias) -> video-editor-agent-system -> veas-coordinator | Full 6-tier post-production assembly line, treatment, audio sync, color grading, sound engineering, Quality Quartet audits, and Master Reviewer gate |
| `/veas-lite` | veas-lite -> veas-coordinator (Lite Mode) | Rapid single-turn operations: instant lossless cuts, audio sync, subtitle burns |

## Workflow Execution

Triggered when the user message starts with `/veas` (not `/veas-lite`) or explicitly requests full VEAS video post-production. Treat everything after `/veas` as the post-production task.

Resolve and load the orchestration skills from the current workspace (`skills/...`) if present, or from the installed Antigravity plugin directory (`~/.gemini/config/plugins/video-editor-agent-system/skills/...`):

1. `video-editor-agent-system/SKILL.md`
2. `veas-coordinator/SKILL.md`

Coordinator orchestrates the 6-tier post-production assembly line:
- **Tier 1 (Creative Strategy)**: Creative Director (`veas-director`), Script & Storyboard (`veas-script`), Storyteller (`veas-storyteller`)
- **Tier 2 (Multimodal Intelligence)**: Asset Ingestion & Probe (`veas-ingest`), Speech Transcriber (`veas-transcriber`), Scene Detector (`veas-scenedetect`), Slow-Motion Master (`veas-slowmo-master`)
- **Tier 3 (Assembly & Synchronization)**: Timeline Assembly Editor (`veas-editor`), Sub-millisecond Audio Waveform Synchronizer (`veas-audiosync`), Beat-Aware Transitions (`veas-transitions`), Photo Animator (`veas-photo-animator`)
- **Tier 4 (Aesthetic Finishing)**: Colorist (`veas-colorist`), Sound Engineer & Loudness (`veas-soundengineer`), Motion Graphics (`veas-motion`), Effects (`veas-effects`), Overlay (`veas-overlay`)
- **Tier 5 (Quality Control & Render)**: The QC Quartet (`veas-qc-auditor`: AV sync skew $|\Delta t| \le 20\text{ ms}$, color gamut clipping $< 0.5\%$, EBU R128 loudness $-14\text{ LUFS} \pm 0.5$, container integrity), Render Executor (`veas-render-executor`), Production Master (`veas-production-master`)
- **Tier 6 (Governance & Delivery)**: Master Reviewer Gate (`veas-master-reviewer`), Documenter (`veas-documenter`), Multi-Platform Publisher (`veas-publisher`), Crop Analyzer (`veas-crop-analyzer`)

## Responsibilities

- Route `/veas` invocations to `veas-coordinator` and enforce the 6-tier assembly line.
- Delegate every specialist step via `invoke_subagent` with `TypeName: self` and `Workspace: inherit` instead of running manual FFmpeg commands in the Coordinator thread.
- Ensure all handoffs use `.veas/handoffs/{TASK_ID}.md` in the active workspace and pass the QC Quartet before delivery.

## Rules

- Never execute destructive overwrites on source media files.
- Always conclude completed orchestration runs with `DONE`.
- See `references/learned_trends.md` for current learned visual/audio trends.
