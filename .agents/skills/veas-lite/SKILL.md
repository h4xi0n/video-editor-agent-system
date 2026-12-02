---
name: veas-lite
description: Token-efficient VEAS entry point for rapid single-turn video operations (instant lossless cuts, audio sync, subtitle burn-in, audio ducking).
disable-model-invocation: true
---

# /veas-lite — VEAS Lite Fast-Path

Workspace entry point for Antigravity `/veas-lite` slash command. Treat everything after `/veas-lite` in the user message as a single-turn fast-path video operation.

## Skill Resolution

Load the portable VEAS Lite skill (from the workspace `skills/` directory or the installed Antigravity plugin at `~/.gemini/config/plugins/video-editor-agent-system/skills/`):

1. `skills/veas-lite/SKILL.md`

## Execution

- Execute single-turn fast-path operations (`veas-lite cut`, `veas-lite sync`, `veas-lite caption`, `veas-lite duck`) without full 6-tier coordinator overhead.
- Never overwrite source media files destructively.
- End completed runs with `DONE`.
