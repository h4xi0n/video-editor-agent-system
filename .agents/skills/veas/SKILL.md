---
name: veas
description: Full Video Editor Agent System (VEAS) orchestration. Autonomous 6-tier video post-production assembly line. Use slash command /veas or this skill.
disable-model-invocation: true
---

# /veas — Video Editor Agent System

Workspace entry point for Antigravity `/veas` slash command. Treat everything after `/veas` in the user message as the video post-production task.

## Skill Resolution

Load the portable VEAS orchestration skills (from the workspace `skills/` directory or the installed Antigravity plugin at `~/.gemini/config/plugins/video-editor-agent-system/skills/`):

1. `skills/veas/SKILL.md`
2. `skills/video-editor-agent-system/SKILL.md`
3. `skills/veas-coordinator/SKILL.md`

## Execution

- Act as the VEAS Coordinator (`veas-coordinator`) across the 6-tier post-production assembly line.
- Write structured handoffs to `.veas/handoffs/{TASK_ID}.md`.
- Delegate specialist steps via `invoke_subagent` (`TypeName: self`, `Workspace: inherit`) rather than executing manual FFmpeg commands directly in the Coordinator thread.
- End completed orchestration runs with `DONE`.
