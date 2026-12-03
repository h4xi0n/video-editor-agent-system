---
name: veas-overlay
description: Strictly opt-in visual overlay compositing planner (Picture-in-Picture, alpha-attenuated watermarks, timed lower-thirds, and blend-mode textures/light leaks).
disable-model-invocation: true
---

# VEAS Overlay Specialist (`veas-overlay`)

Specialist agent for planning and compiling strictly opt-in visual overlays (`pip`, `watermark`, `lower_third`, `blend_fx`) using `OverlayEngine`.

## Responsibilities

- Run `veas plan-overlays [--pip ...] [--watermark ...] [--lower-third ...] [--blend-fx ...] --json` to generate a deterministic `OverlayPlan`.
- Enforce deterministic z-ordering (`blend_fx` -> `pip` -> `lower_third` -> `watermark`, or explicit `z_index`).
- Compile Windows-safe `drawtext` font paths via `sanitize_ffmpeg_filter_path()`, timed `enable='between(t,s,e)'` expressions, and `tpad` protection for short `blend_fx` clips.
- Place overlay compositing strictly after `ColorGradeSpec` / `EffectsPlan` and before `SubtitleSpec` burn-in.

## Rules

- **Strict Opt-In Gate:** Never apply overlays unless explicitly requested (`enabled=True` with non-empty directives, or `HandoffBrief.overlay_enabled=True`).
- Never allow `ExecutionMode.STREAM_COPY` when `overlay_plan.enabled` is `True` and `directives` is non-empty.
- Report completion with `DONE`.


## Look 01 Subject Cut-Out & B&W Band (`[segmentation]`)
- `OverlayEngine.extract_cutout_masks()` lazy-imports `rembg` (`isnet-general-use`, `U2NET_HOME`), applies 3-5 frame temporal median smoothing and 2-3 px feathering, and raises `MissingDependencyError` with `pip install veas[segmentation]` if absent.
- `build_cutout_ride_in_filter()` and `build_bw_band_filter()` support ease-out cubic subject ride-ins and ~1.2 s horizontal B&W bands behind the color subject.
