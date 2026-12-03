"""Unit tests for SlowMotion models and SlowMoMaster engine."""

import json
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from veas.creative.slowmo_master import SlowMoMaster
from veas.models.creative import (
    SlowMotionCandidate,
    SlowMotionPlan,
    SpeedRampSegment,
)
from veas.models.edl import ExecutionMode

pytestmark = pytest.mark.unit


def _make_candidate(**overrides) -> SlowMotionCandidate:
    defaults = dict(
        source_path="clip.mp4",
        start_sec=1.0,
        end_sec=5.0,
        source_fps=120.0,
        target_fps=24.0,
        recommended_speed=0.25,
        slowmo_score=0.88,
        fps_headroom_score=1.0,
        motion_burst_score=0.85,
        stability_score=0.90,
        use_minterpolate=False,
        audio_mode="mute_to_music",
        rationale="120fps native HFR burst",
    )
    defaults.update(overrides)
    return SlowMotionCandidate(**defaults)


def test_slowmo_models_frozen_and_validation():
    cand = _make_candidate()
    assert SlowMotionCandidate.model_validate_json(cand.model_dump_json()) == cand
    with pytest.raises(ValidationError):
        cand.slowmo_score = 0.1  # type: ignore[misc]
    with pytest.raises(ValidationError):
        _make_candidate(end_sec=1.0, start_sec=2.0)
    with pytest.raises(ValidationError):
        _make_candidate(unknown_field="oops")

    seg = SpeedRampSegment(
        phase="slowmo_hold",
        source_path="clip.mp4",
        start_sec=1.5,
        end_sec=4.5,
        speed_factor=0.25,
    )
    assert seg.source_duration_sec == pytest.approx(3.0)
    assert seg.output_duration_sec == pytest.approx(12.0)
    with pytest.raises(ValidationError):
        SpeedRampSegment(
            phase="slowmo_hold",
            source_path="clip.mp4",
            start_sec=5.0,
            end_sec=2.0,
            speed_factor=0.5,
        )

    plan = SlowMotionPlan(task_id="T1", target_fps=24.0, candidates=[cand], ramp_segments=[seg])
    assert SlowMotionPlan.model_validate_json(plan.model_dump_json()) == plan
    with pytest.raises(ValidationError):
        SlowMotionPlan(task_id="", target_fps=24.0)


def test_fps_headroom_and_motion_burst_scoring():
    s120, f120, _, _ = SlowMoMaster.score_window(120.0, 1.0, 4.0, 8.0, 24.0, 1.0)
    s60, f60, _, _ = SlowMoMaster.score_window(60.0, 1.0, 4.0, 8.0, 24.0, 1.0)
    s30, f30, _, _ = SlowMoMaster.score_window(30.0, 1.0, 4.0, 8.0, 24.0, 1.0)
    assert f120 > f60 > f30
    assert s120 > s60 > s30

    s_burst, _, m_burst, _ = SlowMoMaster.score_window(60.0, 1.0, 4.0, 8.0, 24.0, 1.0)
    s_static, _, m_static, _ = SlowMoMaster.score_window(60.0, 1.0, 4.0, 0.5, 0.9, 1.0)
    s_frantic, _, m_frantic, _ = SlowMoMaster.score_window(60.0, 1.0, 4.0, 25.0, 28.0, 1.0)
    assert m_burst > m_static
    assert m_burst > m_frantic
    assert s_burst > s_static
    assert s_burst > s_frantic


def test_analyze_clip_native_hfr_vs_minterpolate(monkeypatch, tmp_path):
    clip = tmp_path / "action.mp4"
    clip.write_bytes(b"")

    def _mock_run(cmd, **_kwargs):
        proc = MagicMock()
        proc.returncode = 0
        if "ffprobe" in str(cmd[0]):
            proc.stdout = json.dumps(
                {
                    "streams": [
                        {
                            "avg_frame_rate": "120/1",
                            "duration": "8.0",
                            "width": 1920,
                            "height": 1080,
                        }
                    ],
                    "format": {"duration": "8.0"},
                }
            )
            proc.stderr = ""
        else:
            proc.stdout = ""
            proc.stderr = "\n".join(f"lavfi.mestimate.max={v}" for v in [4, 6, 18, 22, 8, 5])
        return proc

    monkeypatch.setattr("veas.creative.slowmo_master.subprocess.run", _mock_run)
    master = SlowMoMaster(target_fps=24.0)
    cands_120 = master.analyze_clip(clip, min_confidence=0.4)
    assert len(cands_120) >= 1
    assert cands_120[0].use_minterpolate is False
    assert cands_120[0].recommended_speed == 0.25

    def _mock_run_30(cmd, **_kwargs):
        proc = _mock_run(cmd)
        if "ffprobe" in str(cmd[0]):
            proc.stdout = json.dumps(
                {
                    "streams": [
                        {"avg_frame_rate": "30/1", "duration": "8.0", "width": 1920, "height": 1080}
                    ],
                    "format": {"duration": "8.0"},
                }
            )
        return proc

    monkeypatch.setattr("veas.creative.slowmo_master.subprocess.run", _mock_run_30)
    cands_30 = master.analyze_clip(clip, min_confidence=0.4)
    assert len(cands_30) >= 1
    assert cands_30[0].use_minterpolate is True


def test_speed_ramp_and_edl_conversion():
    master = SlowMoMaster(target_fps=24.0)
    cand = _make_candidate(start_sec=2.0, end_sec=6.0, use_minterpolate=True)
    ramps = master.build_speed_ramp(cand, ramp_in_sec=0.5, ramp_out_sec=0.5)
    assert len(ramps) == 3
    assert [r.phase for r in ramps] == ["ramp_in", "slowmo_hold", "ramp_out"]
    assert ramps[0].start_sec == 2.0
    assert ramps[0].end_sec == 2.5
    assert ramps[1].end_sec == 5.5
    assert ramps[2].end_sec == 6.0
    assert all(r.use_minterpolate for r in ramps)

    short_cand = _make_candidate(start_sec=1.0, end_sec=2.0)
    short_ramps = master.build_speed_ramp(short_cand)
    assert len(short_ramps) == 1
    assert short_ramps[0].phase == "constant"

    edl_segs = master.to_edl_segments(cand)
    assert len(edl_segs) == 3
    assert all(s.execution_mode == ExecutionMode.FRAME_ACCURATE for s in edl_segs)
    assert all(s.slowmo_interpolation == "minterpolate" for s in edl_segs)
    assert all(s.audio_mode == "mute" for s in edl_segs)

    vf = master.build_preview_filtergraph(cand)
    assert "minterpolate=" in vf
    assert "setpts=4.0000*(PTS-STARTPTS)" in vf


def test_analyze_directory_empty_raises(tmp_path):
    master = SlowMoMaster()
    with pytest.raises(ValueError, match="No video files found"):
        master.analyze_directory(tmp_path)


def test_veas06_30p_in_60p_metadata_and_cubic_ramp(tmp_path) -> None:
    """VEAS-06 #7: Extended metadata probing, 30p-in-60p detection, and cubic speed ramp."""
    import json
    from unittest.mock import MagicMock, patch

    from veas.creative.slowmo_master import SlowMoMaster
    from veas.models.creative import SlowMotionCandidate

    sm = SlowMoMaster(target_fps=30.0)
    clip = tmp_path / "clip60.mp4"
    clip.write_bytes(b"fake")

    fake_probe = {
        "streams": [
            {
                "r_frame_rate": "60/1",
                "avg_frame_rate": "60/1",
                "duration": "5.0",
                "width": 1080,
                "height": 1920,
                "color_range": "pc",
                "color_transfer": "bt709",
                "tags": {"rotate": "90"},
            }
        ],
        "format": {"duration": "5.0"},
    }
    mock_proc = MagicMock(returncode=0, stdout=json.dumps(fake_probe))
    with (
        patch("veas.creative.slowmo_master.subprocess.run", return_value=mock_proc),
        patch.object(sm, "detect_30p_in_60p", return_value=True),
    ):
        meta = sm.probe_extended_metadata(clip)
        assert meta["color_range"] == "pc"
        assert meta["rotation"] == 90
        assert meta["is_30p_in_60p"] is True

    # Alternating zero diffs -> 30p-in-60p
    assert sm.detect_30p_in_60p(clip, frame_diffs=[0.0, 5.2, 0.0, 4.8, 0.0, 6.1], fps=60.0) is True
    assert sm.detect_30p_in_60p(clip, frame_diffs=[4.1, 5.2, 4.5, 4.8, 5.0, 6.1], fps=60.0) is False

    frame_map = SlowMoMaster.compute_cubic_frame_map(
        source_fps=60.0, output_fps=30.0, source_duration_sec=2.0, min_speed=0.25, max_speed=1.0
    )
    assert len(frame_map) > 10
    assert all(frame_map[i] <= frame_map[i + 1] for i in range(len(frame_map) - 1))

    cand = SlowMotionCandidate(
        source_path=str(clip),
        start_sec=0.0,
        end_sec=4.0,
        source_fps=60.0,
        target_fps=30.0,
        recommended_speed=0.25,
        slowmo_score=0.9,
        fps_headroom_score=0.8,
        motion_burst_score=0.9,
        stability_score=0.9,
        use_minterpolate=True,
        rationale="test",
    )
    edl_segs = sm.to_edl_segments(cand, use_cubic_ramp=True)
    assert len(edl_segs) == 5
    assert any(s.speed_factor <= 0.3 for s in edl_segs)
