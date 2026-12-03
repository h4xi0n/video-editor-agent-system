---
name: veas-effects
description: Strictly opt-in pure-FFmpeg visual finishing and motion effects planner (film grain, vignette, halation, cinemascope, chromatic aberration, ken burns, beat flash, handheld micro).
disable-model-invocation: true
---

# VEAS Visual Effects Specialist (`veas-effects`)

Specialist agent for planning and compiling strictly opt-in pure-FFmpeg (`libavfilter`) visual finishing and motion effects.

## Responsibilities

- Run `veas plan-effects --effect <preset> --intensity <0.0-1.0> --json` to generate a deterministic `EffectsPlan`.
- Separate `per_segment` geometry effects (`ken_burns`, `handheld_micro`) from `global` post-color finishing effects (`halation_glow`, `chromatic_aberration`, `beat_flash`, `film_grain`, `vignette`, `cinemascope`).
- Ensure `beat_flash` with empty `beat_times` degrades to a valid FFmpeg `null` no-op rather than an empty `eq=brightness=` expression.
- Isolate `halation_glow` pad names (`{pad_prefix}_base`, `{pad_prefix}_src`, `{pad_prefix}_blur`) to prevent `filter_complex` label collisions.

## Rules

- **Strict Opt-In Gate:** Never apply effects unless explicitly requested (`enabled=True`, `--effect`, or `HandoffBrief.cinematic_effects=True`).
- Never allow `ExecutionMode.STREAM_COPY` when `effects_plan.enabled` is `True` and `directives` is non-empty.
- Report completion with `DONE`.


## Look 01 Single-Pass Vignette/Grain Guard
- When `ColorGradeSpec.uses_look01_chain` is active (`vignette=PI/8`, `noise=c0s=4:c0f=t`), `compile_timeline_filtergraph()` skips duplicate `EffectsEngine` `vignette` and `film_grain` directives.
