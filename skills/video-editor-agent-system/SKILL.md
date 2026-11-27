---
name: video-editor-agent-system
description: Autonomous 6-Tier Multi-Agent Post-Production & Video Engineering Framework. Users should invoke /veas slash command or veas skill. Director, Ingest, Transcriber, Scene Detect, Editor, Audio Sync, Colorist, Sound Engineer, Motion, QC Quartet, Master Reviewer, Documenter, Publisher. Low token: /veas-lite.
disable-model-invocation: true
---

# Video Editor Agent System (VEAS)

Primary entry point for autonomous multi-agent video editing and post-production workflows. Load `veas-coordinator` skill when activated.

## Activation

| Command | Skill | Use |
|---------|-------|-----|
| `/veas` | veas (alias) -> video-editor-agent-system -> veas-coordinator | Full 6-tier quality gates, treatments, audio sync, color grading, sound engineering, Quality Quartet audits, and Master Reviewer gate |
| `/veas-lite` | veas-lite -> veas-coordinator (Lite Mode) | Rapid single-turn operations: instant lossless cuts, audio sync, subtitle burns |

Triggered when user message starts with `/veas` (not lite) or explicitly requests full VEAS post-production assembly line.

## 6-Tier Assembly Line

```mermaid
flowchart LR
    User --> Coordinator[VEAS Coordinator]
    Coordinator --> Director[Creative Director]
    Director --> Script[Script & Storyboard]
    Coordinator --> Ingest[Asset Ingestion & Probe]
    Ingest --> Transcriber[Speech Transcriber]
    Ingest --> SceneDetect[Scene Detector]
    Transcriber --> AudioSync[Acoustic Synchronizer]
    SceneDetect --> Editor[Timeline Assembly Editor]
    AudioSync --> Editor
    Editor --> Colorist[Colorist & Grading]
    Editor --> SoundEngineer[Sound Engineer & Loudness]
    Editor --> Motion[Motion Graphics & Subtitles]
    Colorist --> QCQuartet[The QC Quartet]
    SoundEngineer --> QCQuartet
    Motion --> QCQuartet
    QCQuartet --> MasterReviewer[Master Reviewer Gate]
    MasterReviewer --> Documenter[Documenter & Manifest]
    Documenter --> Publisher[Multi-Platform Publisher]
```

## Coordinator Instructions

1. Read `skills/veas-coordinator/SKILL.md` and follow it exactly.
2. Never execute manual FFmpeg shell commands directly in the Coordinator thread — delegate to specialized agents via structured handoffs.
3. Write handoffs to `.veas/handoffs/{TASK_ID}.md`.
4. Delegate every specialist step via `invoke_subagent` tool with `TypeName: self` and `Workspace: inherit`.
5. Enforce strict Pydantic v2 Edit Decision List contracts.
6. Reviewer is the sole merge/delivery gate (`Approved: YES | NO`).

## Responsibilities

- Orchestrate the 6-tier VEAS post-production assembly line from creative direction to final delivery.

## Rules

- Never execute manual FFmpeg commands directly in the coordinator thread.
- Report final completion with `DONE`.
