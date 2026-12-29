"""Tests for the silence & dead-air jump-cut engine."""

from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

from veas.cli.main import cli
from veas.creative.silence_cutter import (
    SilenceCutConfig,
    build_jumpcut_segments,
    detect_kept_ranges,
)
from veas.models.edl import ExecutionMode


def test_detect_kept_ranges_empty_and_silent() -> None:
    cfg = SilenceCutConfig()
    assert detect_kept_ranges(np.zeros(0, dtype=np.float32), 16000, 1.0, cfg) == []
    assert detect_kept_ranges(np.zeros(16000, dtype=np.float32), 16000, 1.0, cfg) == []


def test_detect_kept_ranges_bridges_short_silence_and_cuts_long_silence() -> None:
    sr = 16000
    duration_s = 4.0
    samples = np.zeros(int(sr * duration_s), dtype=np.float32)
    # Active 0.5s - 1.0s
    samples[int(0.5 * sr) : int(1.0 * sr)] = 0.5
    # Short 0.2s gap (1.0s - 1.2s) -> should be bridged (min_silence_s=0.4)
    samples[int(1.2 * sr) : int(1.7 * sr)] = 0.5
    # Long 1.3s gap (1.7s - 3.0s) -> should be cut
    samples[int(3.0 * sr) : int(3.5 * sr)] = 0.5

    cfg = SilenceCutConfig(threshold_db=-35.0, margin_s=0.1, min_silence_s=0.4)
    ranges = detect_kept_ranges(samples, sr, duration_s, cfg)
    assert len(ranges) == 2
    assert ranges[0][0] == pytest.approx(0.4, abs=0.05)
    assert ranges[0][1] == pytest.approx(1.8, abs=0.05)
    assert ranges[1][0] == pytest.approx(2.9, abs=0.05)
    assert ranges[1][1] == pytest.approx(3.6, abs=0.05)


def test_build_jumpcut_segments() -> None:
    src = Path("/tmp/sample.mp4")
    segs = build_jumpcut_segments(src, [(0.4, 1.8), (2.9, 3.6)], execution_mode=ExecutionMode.STREAM_COPY)
    assert len(segs) == 2
    assert segs[0].segment_id == "jumpcut_001"
    assert segs[0].execution_mode == ExecutionMode.STREAM_COPY
    assert segs[1].in_point_sec == pytest.approx(2.9)
    assert segs[1].out_point_sec == pytest.approx(3.6)


def test_cli_cut_silence_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"fake")
    sr = 16000
    fake_samples = np.zeros(sr * 2, dtype=np.float32)
    fake_samples[int(0.5 * sr) : int(1.5 * sr)] = 0.5

    monkeypatch.setattr(
        "veas.creative.silence_cutter.extract_pcm_mono",
        lambda path, sample_rate=16000: fake_samples,
    )
    runner = CliRunner()
    res = runner.invoke(cli, ["cut-silence", str(media), "--json"])
    assert res.exit_code == 0, res.output
    assert '"kept_ranges"' in res.output
    assert '"jumpcut_001"' in res.output
