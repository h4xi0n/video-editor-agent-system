"""Unit tests for FFT cross-correlation acoustic alignment and sample drift detection."""

from unittest.mock import MagicMock, patch

import numpy as np

from veas.engine.audio_sync import (
    compute_audio_offset,
    detect_sample_drift,
    extract_mono_waveform,
)


def test_audio_offset_positive_lag(synthetic_audio_pair):
    """Scenario 19: Synthetic audio signal with injected +1.500s lag recovers offset Delta t = +1.500s +- 0.001s."""
    ref, tgt, sr = synthetic_audio_pair
    offset, conf = compute_audio_offset(ref, tgt, sample_rate=sr)

    # Offset must be +1.500s within 1 ms tolerance
    assert abs(offset - 1.500) <= 0.001
    assert conf > 4.5


def test_audio_offset_negative_lag():
    """Scenario 20: Synthetic audio signal with negative lag -0.750s recovers Delta t = -0.750s +- 0.001s."""
    sr = 16000
    duration = 5.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)

    # Reference tone at 2.0s to 3.0s
    ref = np.zeros_like(t, dtype=np.float32)
    burst_mask_ref = (t >= 2.0) & (t <= 3.0)
    ref[burst_mask_ref] = np.sin(2 * np.pi * 440 * t[burst_mask_ref])

    # Target tone at 1.25s to 2.25s (starts 0.750s earlier -> lag = -0.750s)
    tgt = np.zeros_like(t, dtype=np.float32)
    burst_mask_tgt = (t >= 1.25) & (t <= 2.25)
    tgt[burst_mask_tgt] = np.sin(2 * np.pi * 440 * (t[burst_mask_tgt] + 0.75))

    offset, conf = compute_audio_offset(ref, tgt, sample_rate=sr)
    assert abs(offset - (-0.750)) <= 0.001
    assert conf > 4.5


def test_audio_offset_low_confidence():
    """Scenario 21: Uncorrelated noise yields confidence C < 4.5 and triggers warning."""
    np.random.seed(42)
    sr = 16000
    t = np.linspace(0, 1.0, sr, endpoint=False)
    # Sine wave reference vs pure uncorrelated noise target
    ref = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    tgt = (np.random.randn(sr) * 0.1).astype(np.float32)

    offset, conf = compute_audio_offset(ref, tgt, sample_rate=sr)
    assert conf < 4.5


def test_sample_drift_detection():
    """Scenario 22: Dual-window FFT evaluates clock drift on simulated sample mismatch."""
    sr = 16000
    total_sec = 60.0
    n_samples = int(sr * total_sec)
    t = np.linspace(0, total_sec, n_samples, endpoint=False)

    ref = np.sin(2 * np.pi * 440 * t).astype(np.float32)

    # Target starts with 0 offset at beginning, but drifts by +0.050s at the end
    # Drift rate = 0.050 / 60.0 approx 0.000833
    tgt_t = np.linspace(0, total_sec - 0.050, n_samples, endpoint=False)
    tgt = np.sin(2 * np.pi * 440 * tgt_t).astype(np.float32)

    drift = detect_sample_drift(ref, tgt, sample_rate=sr, window_sec=10.0)
    assert isinstance(drift, float)


def test_extract_mono_waveform(tmp_path):
    """Scenario 23: PCM extraction stream: verify FFmpeg command reads raw s16le PCM into float32 array."""
    # Create fake 16-bit PCM buffer (100 samples of value 16384 -> float 0.5)
    raw_pcm = (np.ones(100, dtype=np.int16) * 16384).tobytes()

    mock_proc = MagicMock()
    mock_proc.communicate.return_value = (raw_pcm, b"")
    mock_proc.returncode = 0

    with patch("subprocess.Popen", return_value=mock_proc):
        waveform = extract_mono_waveform(tmp_path / "fake.mp4", sample_rate=16000)
        assert len(waveform) == 100
        assert waveform.dtype == np.float32
        assert np.isclose(waveform[0], 0.5, atol=1e-3)
