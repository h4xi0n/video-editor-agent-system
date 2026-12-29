"""Tests for beat-locked energy-curve segmentation and speed-ramp snapping."""

import numpy as np
import pytest

from veas.creative.pacing_engine import compute_energy_curve, segment_energy_phases
from veas.creative.slowmo_master import snap_speed_ramp_to_beats, snap_timestamps_to_beats


def test_compute_energy_curve_and_segment_phases() -> None:
    sr = 16000
    # 1s quiet, 1s loud, 1s quiet
    quiet = np.full(sr, 0.05, dtype=np.float32)
    loud = np.full(sr, 0.9, dtype=np.float32)
    samples = np.concatenate([quiet, loud, quiet])

    times, energy = compute_energy_curve(samples, sr, hop_length=512, n_fft=1024)
    assert times.size == energy.size
    assert energy.size > 0
    assert float(np.max(energy)) == pytest.approx(1.0)

    phases = segment_energy_phases(times, energy, high_threshold=0.65, low_threshold=0.35)
    labels = [p[2] for p in phases]
    assert "low" in labels
    assert "high" in labels


def test_snap_timestamps_and_speed_ramp_to_beats() -> None:
    beats = [0.5, 1.0, 1.5, 2.0, 2.5]
    snapped = snap_timestamps_to_beats([0.48, 1.05, 3.5], beats, max_snap_s=0.1)
    assert snapped == [0.5, 1.0, 3.5]

    start_s, end_s = snap_speed_ramp_to_beats(0.95, 2.04, beats, max_snap_s=0.1)
    assert (start_s, end_s) == (1.0, 2.0)

    # Collapsing to same beat should preserve original window
    orig = snap_speed_ramp_to_beats(0.98, 1.02, beats, max_snap_s=0.1)
    assert orig == (0.98, 1.02)
