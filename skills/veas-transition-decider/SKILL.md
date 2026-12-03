---
name: veas-transition-decider
description: Tier 3 editorial cut-boundary classifier deciding hard cuts, J/L split-edits, and stylized transitions.
disable-model-invocation: true
---

# VEAS Transition Decider (`veas-transition-decider`)

Tier 3 Editorial Assembly specialist responsible for classifying every adjacent clip boundary into `hard_cut`, `j_cut`, `l_cut`, or `transition` using deterministic zero-token rules.

## Responsibilities

- Run `veas decide-transitions <paths...> --enabled --editorial auto --json` to produce an editorial `TransitionPlan`.
- Classify macro-boundaries (act transitions, `scene_delta >= 0.60`, or `beat_energy >= 0.75` within `snap_tolerance_sec`) as stylized `transition` directives.
- Classify dialogue/speech-overlap boundaries as `j_cut` (`audio_lead_sec` 0.5–1.5s) or `l_cut` (`audio_linger_sec` 0.5–1.5s), clamped to `<= 0.35 * min(D_i, D_{i+1})`.
- Default intra-act continuity and micro-cuts (`D_i < 1.2s` or clamped overlap `< 0.10s`) to `hard_cut` (`duration_sec = 0.0`) so `STREAM_COPY` remains eligible for hard-cut-only plans.

## Rules

- **Strict Opt-In Gate:** Never emit directives when `enabled=False` (`--disabled`).
- Degrade gracefully when optional Tier 1/2 intelligence (`storyline_plan`, `scene_deltas`, `speech_intervals`, `beat_times`) is absent.
- Report completion with `DONE`.


## Look 01 `beat_sync_reel` Editorial Profile
- `editorial_profile="beat_sync_reel"` forbids `whip_pan`, `glitch_displace`, `circleopen`, `pixelize`, `directional_warp`, and whiteout flashes.
- `validate_look01_edit_plan()` validates `edit.json` (`Look01EditPlan`) and forbids repeated clips except `is_end_ramp=True` or `is_bw_band=True` snippets.
