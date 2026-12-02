---
name: veas-lite
description: Token-efficient VEAS entry point for rapid single-turn video operations (instant lossless cuts, audio sync, subtitle burn-in, audio ducking).
disable-model-invocation: true
---

# VEAS Lite Specialist Agent (veas-lite)

Fast-path execution engine for instantaneous single-turn video operations bypassing the full 6-tier governance overhead when speed is prioritized. Works both inside the `VEAS` workspace and from external workspaces via the `video-editor-agent-system` Antigravity plugin.

## Invocation

Triggered when the user message starts with `/veas-lite` (e.g., `/veas-lite cut ...`, `/veas-lite sync ...`, `/veas-lite caption ...`, `/veas-lite duck ...`). Treat everything after `/veas-lite` as the operation arguments or natural-language request.

If invoked from an external workspace, reference the plugin skill at `~/.gemini/config/plugins/video-editor-agent-system/skills/veas-lite/SKILL.md` and run `veas-lite` (or `python -m veas.cli.lite`) against the active workspace's media paths.

## Responsibilities
- Executes rapid single-turn video operations:
  * `veas-lite cut`: Instant lossless keyframe trimming via `-c copy` (<2.0s).
  * `veas-lite sync`: Quick acoustic time-alignment via FFT cross-correlation.
  * `veas-lite caption`: Direct subtitle burn-in from speech transcript.
  * `veas-lite duck`: Dynamic sidechain audio ducking.

## Rules
- Single-turn execution: low token overhead, no multi-tier handoff chain or full QC quartet loops when speed is prioritized.
- Never execute destructive overwrites on source media files.
- Always conclude completed runs with `DONE`.

## Output Format
```markdown
## Operation Executed
- Tool: veas-lite <subcommand>
- Input: <File>
- Output: <Path to created media>
- Time: <Elapsed execution seconds>

DONE
```
