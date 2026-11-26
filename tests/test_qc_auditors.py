"""Unit and integration tests for the Quality Control (QC) Quartet audit suite."""

from pathlib import Path

from veas.engine.qc.avsync import audit_avsync
from veas.engine.qc.color import audit_color
from veas.engine.qc.loudness import audit_loudness
from veas.engine.qc.orchestrator import run_qc_quartet
from veas.engine.qc.render import audit_render
from veas.models.qc import AuditStatus, AuditType


def test_avsync_pass():
    """Scenario 33: AV sync auditor: skew <= 20ms yields PASS."""
    mock_packets = (
        "codec_type=video pts_time=0.000\n"
        "codec_type=audio pts_time=0.005\n"
        "codec_type=video pts_time=0.033\n"
        "codec_type=audio pts_time=0.035\n"
    )
    rep = audit_avsync(
        Path("clean.mp4"), task_id="TEST-AV", tolerance_ms=20.0, mock_output=mock_packets
    )
    assert rep.status == AuditStatus.PASS
    assert rep.measured_metrics["max_pts_skew_ms"] <= 20.0
    assert rep.remediation_guidance is None


def test_avsync_fail():
    """Scenario 34: AV sync auditor: skew of 45ms yields FAIL with remediation guidance for veas-audiosync."""
    mock_packets = "codec_type=video pts_time=0.000\ncodec_type=audio pts_time=0.045\n"
    rep = audit_avsync(
        Path("skewed.mp4"), task_id="TEST-AV-FAIL", tolerance_ms=20.0, mock_output=mock_packets
    )
    assert rep.status == AuditStatus.FAIL
    assert rep.measured_metrics["max_pts_skew_ms"] >= 45.0
    assert rep.remediation_guidance is not None
    assert "veas-audiosync" in rep.remediation_guidance


def test_color_pass():
    """Scenario 35: Color gamut auditor: luminance clipping < 0.5% yields PASS."""
    mock_stats = "frame=100 YLOW=0.001 YHIGH=0.002"
    rep = audit_color(
        Path("grade.mp4"), task_id="TEST-COLOR", clipping_tolerance=0.005, mock_output=mock_stats
    )
    assert rep.status == AuditStatus.PASS
    assert rep.measured_metrics["highlight_clipping_ratio"] <= 0.005
    assert rep.remediation_guidance is None


def test_color_clipping_fail():
    """Scenario 36: Color gamut auditor: highlight clipping > 2.0% yields FAIL with remediation guidance for veas-colorist."""
    mock_stats = "frame=100 YLOW=0.001 YHIGH=0.025"  # 2.5% clipping > 0.5% tolerance
    rep = audit_color(
        Path("clipped.mp4"),
        task_id="TEST-COLOR-FAIL",
        clipping_tolerance=0.005,
        mock_output=mock_stats,
    )
    assert rep.status == AuditStatus.FAIL
    assert rep.measured_metrics["highlight_clipping_ratio"] > 0.005
    assert rep.remediation_guidance is not None
    assert "veas-colorist" in rep.remediation_guidance


def test_loudness_pass():
    """Scenario 37: Loudness auditor: Integrated Loudness -14.1 LUFS and True Peak -1.2 dBTP yields PASS."""
    mock_ebur128 = (
        "Integrated loudness:\n"
        "  I:         -14.1 LUFS\n"
        "Loudness range:\n"
        "  LRA:         5.2 LU\n"
        "True peak:\n"
        "  Peak:       -1.2 dBFS\n"
    )
    rep = audit_loudness(
        Path("master.mp4"),
        task_id="TEST-LOUD",
        target_lufs=-14.0,
        lufs_tolerance=0.5,
        true_peak_max_dbtp=-1.0,
        mock_output=mock_ebur128,
    )
    assert rep.status == AuditStatus.PASS
    assert abs(rep.measured_metrics["integrated_lufs"] - (-14.0)) <= 0.5
    assert rep.measured_metrics["true_peak_dbtp"] <= -1.0


def test_loudness_peak_fail():
    """Scenario 38: Loudness auditor: True Peak peaking at +0.5 dBTP yields FAIL with remediation guidance for veas-soundengineer."""
    mock_ebur128 = (
        "Integrated loudness:\n"
        "  I:         -14.0 LUFS\n"
        "Loudness range:\n"
        "  LRA:         5.0 LU\n"
        "True peak:\n"
        "  Peak:       +0.5 dBFS\n"
    )
    rep = audit_loudness(
        Path("peaking.mp4"),
        task_id="TEST-LOUD-FAIL",
        target_lufs=-14.0,
        lufs_tolerance=0.5,
        true_peak_max_dbtp=-1.0,
        mock_output=mock_ebur128,
    )
    assert rep.status == AuditStatus.FAIL
    assert rep.measured_metrics["true_peak_dbtp"] > -1.0
    assert rep.remediation_guidance is not None
    assert "veas-soundengineer" in rep.remediation_guidance


def test_render_integrity_pass():
    """Scenario 39: Render integrity auditor: MOOV atom at start and 0 decode errors yields PASS."""
    mock_data = {
        "has_moov_atom_at_start": True,
        "decode_errors_count": 0,
        "duration_delta_audio_video_ms": 5.0,
    }
    rep = audit_render(Path("clean.mp4"), task_id="TEST-RENDER", mock_data=mock_data)
    assert rep.status == AuditStatus.PASS
    assert rep.measured_metrics["has_moov_atom_at_start"] is True
    assert rep.measured_metrics["decode_errors_count"] == 0


def test_render_integrity_fail():
    """Scenario 40: Render integrity auditor: decode errors yield FAIL with remediation guidance for veas-editor."""
    mock_data = {
        "has_moov_atom_at_start": True,
        "decode_errors_count": 5,
        "duration_delta_audio_video_ms": 200.0,
    }
    rep = audit_render(Path("corrupt.mp4"), task_id="TEST-RENDER-FAIL", mock_data=mock_data)
    assert rep.status == AuditStatus.FAIL
    assert rep.measured_metrics["decode_errors_count"] == 5
    assert rep.remediation_guidance is not None
    assert "veas-editor" in rep.remediation_guidance


def test_qc_orchestrator_full_run(tmp_path):
    """Scenario 41: Quality Quartet orchestrator: executes all 4 audits, outputs markdown reports, aggregates status."""
    mock_av = "codec_type=video pts_time=0.000\ncodec_type=audio pts_time=0.005"
    mock_color = "YHIGH=0.001 YLOW=0.001"
    mock_loud = "I: -14.0 LUFS\nPeak: -1.5 dBFS\nLRA: 4.0 LU"
    mock_render = {
        "has_moov_atom_at_start": True,
        "decode_errors_count": 0,
        "duration_delta_audio_video_ms": 0.0,
    }

    qc_dir = tmp_path / "qc"
    overall_status, reports = run_qc_quartet(
        Path("test.mp4"),
        task_id="FULL-QC-01",
        qc_dir=qc_dir,
        mock_avsync=mock_av,
        mock_color=mock_color,
        mock_loudness=mock_loud,
        mock_render=mock_render,
    )

    assert overall_status == AuditStatus.PASS
    assert len(reports) == 4
    assert AuditType.AV_SYNC in reports
    assert AuditType.COLOR in reports
    assert AuditType.LOUDNESS in reports
    assert AuditType.RENDER in reports

    # Verify markdown files written
    for a_type in [AuditType.AV_SYNC, AuditType.COLOR, AuditType.LOUDNESS, AuditType.RENDER]:
        report_file = qc_dir / f"FULL-QC-01-{a_type.value}.md"
        assert report_file.exists()
        content = report_file.read_text(encoding="utf-8")
        assert f"QC Audit Report: {a_type.value.upper()}" in content
