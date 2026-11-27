"""Unit tests for conditional, focus-aware CropAnalyzer (VEAS-03)."""

import sys
from pathlib import Path

import numpy as np

from veas.creative.crop_analyzer import CropAnalyzer, is_crop_required
from veas.models.creative import CropAnalysisResult, CropKeyframe, CropWindow


def test_matching_ar_16x9_skips_crop(monkeypatch):
    """Matching AR (1920x1080 -> 16:9) returns crop_required=False and skips frame decoding."""
    analyzer = CropAnalyzer()
    monkeypatch.setattr(analyzer, "_probe_dimensions", lambda _p: (1920, 1080, 5.0))

    def _fail_if_called(*_args, **_kwargs):
        raise AssertionError("Frame decoder must NOT be called when AR matches")

    monkeypatch.setattr(analyzer, "_extract_gray_frames", _fail_if_called)

    result = analyzer.analyze_crop(Path("video.mp4"), target_aspect_ratio="16:9")
    assert result.crop_required is False
    assert result.mode == "identity"
    assert result.window.width == 1920
    assert result.window.height == 1080
    assert result.window.x == 0
    assert result.window.y == 0
    assert result.ffmpeg_filter is None
    assert analyzer.build_crop_filter(result) is None
    assert is_crop_required(1280, 720, "16:9") is False


def test_mismatched_ar_16x9_to_9x16_even_dimensions(monkeypatch):
    """1920x1080 -> 9:16 computes even-aligned 608x1080 crop window."""
    analyzer = CropAnalyzer()
    monkeypatch.setattr(analyzer, "_probe_dimensions", lambda _p: (1920, 1080, 5.0))
    monkeypatch.setattr(analyzer, "_extract_gray_frames", lambda *_a, **_kw: [])

    result = analyzer.analyze_crop(Path("video.mp4"), target_aspect_ratio="9:16")
    assert result.crop_required is True
    assert result.window.width == 608
    assert result.window.height == 1080
    assert result.window.width % 2 == 0
    assert result.window.height % 2 == 0
    assert result.ffmpeg_filter == "crop=608:1080:656:0"


def test_mismatched_ar_4x5_and_1x1(monkeypatch):
    """1920x1080 -> 4:5 and 1:1 return even-aligned crop dimensions and valid filters."""
    analyzer = CropAnalyzer()
    monkeypatch.setattr(analyzer, "_probe_dimensions", lambda _p: (1920, 1080, 5.0))
    monkeypatch.setattr(analyzer, "_extract_gray_frames", lambda *_a, **_kw: [])

    res_4x5 = analyzer.analyze_crop(Path("video.mp4"), target_aspect_ratio="4:5")
    assert res_4x5.crop_required is True
    assert res_4x5.window.width % 2 == 0
    assert res_4x5.window.height % 2 == 0
    assert res_4x5.window.width == 864
    assert res_4x5.window.height == 1080
    assert res_4x5.ffmpeg_filter is not None and res_4x5.ffmpeg_filter.startswith("crop=")

    res_1x1 = analyzer.analyze_crop(Path("video.mp4"), target_aspect_ratio="1:1")
    assert res_1x1.crop_required is True
    assert res_1x1.window.width == 1080
    assert res_1x1.window.height == 1080


def test_subject_off_center_right_shifts_crop_window(monkeypatch):
    """High-contrast subject on right side shifts crop window right within bounds."""
    analyzer = CropAnalyzer()
    monkeypatch.setattr(analyzer, "_probe_dimensions", lambda _p: (1920, 1080, 2.0))
    monkeypatch.setitem(sys.modules, "cv2", None)

    # Synthetic 320x180 gray frame with bright vertical bar near right edge (x ~ 250 / 320)
    frame1 = np.zeros((180, 320), dtype=np.uint8)
    frame1[40:140, 230:270] = 255
    frame2 = np.zeros((180, 320), dtype=np.uint8)
    frame2[40:140, 235:275] = 255

    monkeypatch.setattr(
        analyzer,
        "_extract_gray_frames",
        lambda *_a, **_kw: [(0.0, frame1), (0.5, frame2)],
    )

    result = analyzer.analyze_crop(Path("video.mp4"), target_aspect_ratio="9:16")
    assert result.crop_required is True
    assert result.window.x > 656  # shifted right from center (1920 - 608) / 2 = 656
    assert 0 <= result.window.x <= 1920 - 608


def test_subject_at_extreme_edge_clamps_within_bounds():
    """Extreme focus centers at 0.0 and 1.0 clamp strictly within [0, src_w - crop_w]."""
    analyzer = CropAnalyzer()
    raw = [
        (0.0, 0.0, 0.0, 0.9, "saliency"),
        (0.5, 1.0, 1.0, 0.9, "saliency"),
    ]
    kfs = analyzer._smooth_and_clamp(
        raw, src_w=1920, src_h=1080, crop_w=608, crop_h=1080, ema_alpha=1.0, deadband_ratio=0.0
    )
    assert kfs[0].x == 0
    assert kfs[1].x == 1920 - 608
    assert all(0 <= k.x <= 1920 - 608 for k in kfs)
    assert all(0 <= k.y <= 0 for k in kfs)


def test_temporal_smoothing_reduces_jitter():
    """EMA smoothing + deadband reduces step-to-step variance across alternating centers."""
    analyzer = CropAnalyzer()
    raw_xs = [0.2, 0.8, 0.2, 0.8, 0.2, 0.8]
    raw = [(i * 0.5, x, 0.5, 0.7, "saliency") for i, x in enumerate(raw_xs)]
    kfs = analyzer._smooth_and_clamp(
        raw, src_w=1920, src_h=1080, crop_w=608, crop_h=1080, ema_alpha=0.2, deadband_ratio=0.02
    )
    raw_diffs = [abs((raw_xs[i + 1] - raw_xs[i]) * 1920) for i in range(len(raw_xs) - 1)]
    smooth_diffs = [abs(kfs[i + 1].x - kfs[i].x) for i in range(len(kfs) - 1)]
    assert max(smooth_diffs) < min(raw_diffs)


def test_cv2_unavailable_fallback(monkeypatch):
    """When cv2 is unavailable, CropAnalyzer falls back to NumPy/SciPy saliency without ImportError."""
    analyzer = CropAnalyzer()
    monkeypatch.setitem(sys.modules, "cv2", None)
    frame = np.zeros((180, 320), dtype=np.uint8)
    frame[50:120, 100:140] = 200
    cx, cy, conf, src = analyzer._detect_focus_in_frame(frame, None)
    assert 0.0 <= cx <= 1.0
    assert 0.0 <= cy <= 1.0
    assert conf > 0.0
    assert src == "saliency"


def test_build_crop_filter_static_vs_keyframed():
    """Static mode emits crop=w:h:x:y; keyframed mode emits piecewise-linear if(between(...))."""
    analyzer = CropAnalyzer()
    static_res = CropAnalysisResult(
        source_path="v.mp4",
        source_width=1920,
        source_height=1080,
        target_aspect_ratio="9:16",
        crop_required=True,
        mode="static",
        window=CropWindow(x=656, y=0, width=608, height=1080),
        keyframes=[CropKeyframe(timestamp_sec=0.0, x=656, y=0)],
    )
    assert analyzer.build_crop_filter(static_res) == "crop=608:1080:656:0"

    kf_res = CropAnalysisResult(
        source_path="v.mp4",
        source_width=1920,
        source_height=1080,
        target_aspect_ratio="9:16",
        crop_required=True,
        mode="keyframed",
        window=CropWindow(x=200, y=0, width=608, height=1080),
        keyframes=[
            CropKeyframe(timestamp_sec=0.0, x=200, y=0),
            CropKeyframe(timestamp_sec=2.0, x=900, y=0),
        ],
    )
    flt = analyzer.build_crop_filter(kf_res)
    assert flt is not None
    assert flt.startswith("crop=608:1080:'if(between(t,0.000,2.000),")
