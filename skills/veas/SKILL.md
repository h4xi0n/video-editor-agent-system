---
name: veas
description: Full Video Editor Agent System (VEAS) orchestration. Autonomous 6-tier video post-production assembly line. Use slash command /veas or this skill.
disable-model-invocation: true
---

# /veas (alias)

This skill exists so **`/veas`** appears in the Antigravity slash command menu and skill picker.

## Activation

| Command | Skill | Use |
|---------|-------|-----|
| `/veas` | veas (alias) -> video-editor-agent-system -> veas-coordinator | Full 6-tier post-production assembly line, treatment, audio sync, color grading, sound engineering, Quality Quartet audits, and Master Reviewer gate |
| `/veas-lite` | veas-lite -> veas-coordinator (Lite Mode) | Rapid single-turn operations: instant lossless cuts, audio sync, subtitle burns |

## Workflow Execution

Triggered when the user message starts with `/veas` (not lite) or explicitly requests full VEAS video post-production.

Loads:
1. `skills/video-editor-agent-system/SKILL.md`
2. `skills/veas-coordinator/SKILL.md`

Coordinator orchestrates the 6-tier post-production assembly line:
- **Tier 1 (Creative Strategy)**: Creative Director (`veas-director`), Script & Storyboard (`veas-script`)
- **Tier 2 (Multimodal Intelligence)**: Asset Ingestion & Probe (`veas-ingest`), Speech Transcriber (`veas-transcriber`), Scene Detector (`veas-scenedetect`)
- **Tier 3 (Assembly & Synchronization)**: Timeline Assembly Editor (`veas-editor`), Sub-millisecond Audio Waveform Synchronizer (`veas-audiosync`)
- **Tier 4 (Aesthetic Finishing)**: Colorist (`veas-colorist`), Sound Engineer & Loudness (`veas-soundengineer`), Motion Graphics (`veas-motion`)
- **Tier 5 (Quality Control & Render)**: The QC Quartet (`veas-qc-auditor`: AV sync skew $|\\Delta t| \\le 20\\text{ ms}$, color gamut clipping $< 0.5\\%$, EBU R128 loudness $-14\\text{ LUFS} \\pm 0.5$, container integrity), Render Executor (`veas-render-executor`)
- **Tier 6 (Governance & Delivery)**: Master Reviewer Gate (`veas-master-reviewer`), Documenter (`veas-documenter`), Multi-Platform Publisher (`veas-publisher`)

## Responsibilities

- Route `/veas` invocations to `veas-coordinator` and enforce the 6-tier assembly line.
- Ensure all handoffs use `.veas/handoffs/{TASK_ID}.md` and pass the QC Quartet before delivery.

## Rules

- Never execute destructive overwrites on source media files.
- Always conclude completed orchestration runs with `DONE`.
