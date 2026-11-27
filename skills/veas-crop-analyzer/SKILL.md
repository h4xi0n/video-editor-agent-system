---
name: veas-crop-analyzer
description: Conditional, focus-aware aspect-ratio crop analyzer using optional OpenCV face detection with pure-NumPy/SciPy saliency and FFmpeg fallback.
disable-model-invocation: true
---

# VEAS Smart Crop Analyzer (`veas-crop-analyzer`)

Specialist agent for conditional aspect-ratio reframing (`9:16`, `4:5`, `1:1`, `16:9`) with local subject-focus tracking and temporal stabilization.

## Responsibilities

- Run `veas analyze-crop <input_path> --target-ar <ar> --json` to evaluate aspect-ratio mismatch and compute a `CropAnalysisResult`.
- Enforce the conditional AR gate: when `|src_ar - dst_ar| / dst_ar <= tolerance` (default `0.02`), return `crop_required=False`, `mode="identity"`, `ffmpeg_filter=None`, and skip frame decoding.
- Use optional OpenCV (`cv2.CascadeClassifier`) face detection first, falling back gracefully to pure-NumPy/SciPy motion + edge saliency or safe center crop without raising `ImportError`.
- Apply EMA temporal smoothing, deadband hysteresis, even-dimension alignment (`width % 2 == 0`, `height % 2 == 0`), and strict source bounds clamping.

## Rules

- Never crop when `crop_required=False`; `build_crop_filter()` must return `None` for identity aspect ratios.
- Never allow `ExecutionMode.STREAM_COPY` when `crop_filter` is active on a `TimelineEDL`.
- Report completion with `DONE`.
