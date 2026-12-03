---
name: veas-transitions
description: Strictly opt-in beat-aware FFmpeg xfade and acrossfade transition planner for multi-segment timelines.
disable-model-invocation: true
---

# VEAS Transitions Specialist (`veas-transitions`)

Specialist agent for planning and compiling strictly opt-in cinematic video (`xfade`) and audio (`acrossfade`) transitions between adjacent timeline segments.

## Responsibilities

- Run `veas plan-transitions <paths...> --enabled --preset <preset> --editorial <auto|uniform> --backend <auto|ffmpeg|moderngl|opencv> --json` to generate a `TransitionPlan` with safety-clamped durations and recursive `xfade` offsets.
- Support Tier A `xfade=transition=custom:expr=...` (`luma_fade` smoothstep luminance wipe, `whip_pan` eased directional wipe) and split-edit `j_cut` / `l_cut` audio overlap (`acrossfade` + `apad`) without video/audio offset drift.
- Support optional Tier B `moderngl` (`gl-transitions` MIT/BSD shaders) and OpenCV Farneback (`opencv_flow`) backends with deterministic fallback to Tier A (`ffmpeg_custom` / `ffmpeg_xfade`) when GPU/optional extras are unavailable.
- Support optical `flare_leak` transitions (`FlareSpec`: procedural `gblur` + `colorbalance` + `blend=all_mode=screen`, or `--flare-asset` `scale2ref` overlay) strictly on `[vconcat]`.
- Support opt-in transition SFX (`--sfx`, `--sfx-preset`, `--sfx-path`, `--sfx-gain-db`) attaching `TransitionSfxSpec` (`whoosh_soft`, `whoosh_whip`, `riser`, `impact_sub`, `flare_shimmer`).
- Snap transition offsets to `beat_times` when an audio beat map is available, without violating `0 <= offset_sec` or `duration_sec <= 0.45 * min(D_i, D_{i+1})`.
- Pair every video `xfade` directive with a matching audio `acrossfade` curve (`tri`, `qsin`, `esin`, `exp`, `log`).
- Ensure per-segment stream normalization (`fps`, `scale`, `pad`, `setsar=1`, `format=yuv420p`, `settb=AVTB`) is applied before `xfade` when transitions are enabled.

## Rules

- **Strict Opt-In Gate:** Never inject transitions unless explicitly requested (`enabled=True`, `--enabled`, or `HandoffBrief.cinematic_transitions=True`). When disabled, emit an empty `TransitionPlan` and preserve standard `concat`.
- Never allow `ExecutionMode.STREAM_COPY` when `transition_plan.enabled` contains `j_cut`, `l_cut`, or `transition` directives (`hard_cut`-only plans remain `STREAM_COPY`-eligible).
- Report completion with `DONE`.


## Look 01 Reel Transitions (`strip_transition`, `wheel_portal`)
- `strip_transition`: creeping top/bottom bars (`build_strip_transition_filter`).
- `wheel_portal`: radial-blurred zoom through a tracked tyre/wheel center (`build_wheel_portal_filter`).
- Respects `editorial_profile="beat_sync_reel"` constraints.
