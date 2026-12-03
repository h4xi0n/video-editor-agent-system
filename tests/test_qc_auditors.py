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


def test_audit_transition_audio_pass_desync_collision_and_peak(monkeypatch, tmp_path):
    """VEAS-03 #8 & Edge #3: Earshot transition audio QC validates sync <= 40ms, collisions, and true peak."""
    import numpy as np

    from veas.engine.qc.transition_audio import audit_transition_audio
    from veas.models.creative import TransitionDirective, TransitionPlan, TransitionSfxSpec

    sr = 16000
    # Transition midpoint at 2.00s -> place synthetic impulse centered at 2.01s (10 ms error -> PASS)
    waveform = np.zeros(sr * 4, dtype=np.float32)
    center = int(2.01 * sr)
    waveform[center - 80 : center + 80] = 0.5

    monkeypatch.setattr(
        "veas.engine.qc.transition_audio.extract_mono_waveform",
        lambda *_a, **_kw: waveform,
    )

    plan = TransitionPlan(
        task_id="QC-SFX-01",
        enabled=True,
        directives=[
            TransitionDirective(
                from_segment_id="seg_00",
                to_segment_id="seg_01",
                duration_sec=0.50,
                offset_sec=1.75,  # midpoint = 2.00
                sfx=TransitionSfxSpec(
                    preset="whoosh_soft", peak_offset_sec=0.25, duration_sec=0.50
                ),
            )
        ],
        total_overlap_sec=0.5,
        effective_duration_sec=5.5,
    )

    mock_loud_ok = "I: -14.0 LUFS\nTrue peak: -1.4 dBFS\nLRA: 4.5 LU"
    rep_ok = audit_transition_audio(
        tmp_path / "out.mp4",
        "QC-SFX-01",
        plan,
        mock_loudness=mock_loud_ok,
    )
    assert rep_ok.status == AuditStatus.PASS
    assert rep_ok.audit_type == AuditType.TRANSITION_AUDIO
    assert rep_ok.measured_metrics["max_sync_error_ms"] <= 40.0
    assert rep_ok.measured_metrics["collisions_count"] == 0

    # Desync > 40 ms (impulse at 2.12s -> 120 ms error -> FAIL)
    waveform_desync = np.zeros(sr * 4, dtype=np.float32)
    bad_center = int(2.12 * sr)
    waveform_desync[bad_center - 80 : bad_center + 80] = 0.5
    monkeypatch.setattr(
        "veas.engine.qc.transition_audio.extract_mono_waveform",
        lambda *_a, **_kw: waveform_desync,
    )
    rep_desync = audit_transition_audio(
        tmp_path / "out.mp4",
        "QC-SFX-02",
        plan,
        mock_loudness=mock_loud_ok,
    )
    assert rep_desync.status == AuditStatus.FAIL
    assert rep_desync.measured_metrics["max_sync_error_ms"] > 40.0

    # True peak > -1.0 dBTP -> FAIL
    monkeypatch.setattr(
        "veas.engine.qc.transition_audio.extract_mono_waveform",
        lambda *_a, **_kw: waveform,
    )
    rep_peak = audit_transition_audio(
        tmp_path / "out.mp4",
        "QC-SFX-03",
        plan,
        mock_loudness="I: -13.0 LUFS\nTrue peak: -0.3 dBFS\nLRA: 4.5 LU",
    )
    assert rep_peak.status == AuditStatus.FAIL

    # Collision across overlapping back-to-back SFX windows -> FAIL
    colliding_plan = TransitionPlan(
        task_id="QC-SFX-04",
        enabled=True,
        directives=[
            TransitionDirective(
                from_segment_id="seg_00",
                to_segment_id="seg_01",
                duration_sec=0.40,
                offset_sec=1.80,
                sfx=TransitionSfxSpec(
                    preset="whoosh_soft", peak_offset_sec=0.25, duration_sec=0.80
                ),
            ),
            TransitionDirective(
                from_segment_id="seg_01",
                to_segment_id="seg_02",
                duration_sec=0.40,
                offset_sec=2.00,
                sfx=TransitionSfxSpec(
                    preset="whoosh_soft", peak_offset_sec=0.25, duration_sec=0.80
                ),
            ),
        ],
        total_overlap_sec=0.8,
        effective_duration_sec=5.2,
    )
    rep_col = audit_transition_audio(
        tmp_path / "out.mp4",
        "QC-SFX-04",
        colliding_plan,
        mock_loudness=mock_loud_ok,
    )
    assert rep_col.status == AuditStatus.FAIL
    assert rep_col.measured_metrics["collisions_count"] >= 1


def test_run_qc_quartet_with_transition_plan(monkeypatch, tmp_path):
    """VEAS-03 #9: run_qc_quartet appends TRANSITION_AUDIO only when transition_plan has active SFX."""
    import numpy as np

    from veas.models.creative import TransitionDirective, TransitionPlan, TransitionSfxSpec

    waveform = np.zeros(16000 * 4, dtype=np.float32)
    waveform[16000 * 2 - 40 : 16000 * 2 + 40] = 0.4
    monkeypatch.setattr(
        "veas.engine.qc.transition_audio.extract_mono_waveform",
        lambda *_a, **_kw: waveform,
    )

    plan = TransitionPlan(
        task_id="QC-QUARTET-SFX",
        enabled=True,
        directives=[
            TransitionDirective(
                from_segment_id="seg_00",
                to_segment_id="seg_01",
                duration_sec=0.50,
                offset_sec=1.75,
                sfx=TransitionSfxSpec(
                    preset="whoosh_soft", peak_offset_sec=0.25, duration_sec=0.50
                ),
            )
        ],
        total_overlap_sec=0.5,
        effective_duration_sec=5.5,
    )

    status, reports = run_qc_quartet(
        tmp_path / "test.mp4",
        task_id="QC-QUARTET-SFX",
        qc_dir=tmp_path / "qc",
        mock_avsync="pts_time:0.000",
        mock_color="[Parsed_signalstats_0] YAVG:120 YMIN:16 YMAX:235",
        mock_loudness="I: -14.0 LUFS\nTrue peak: -1.5 dBFS\nLRA: 5.0 LU",
        mock_render={
            "has_moov_atom_at_start": True,
            "decode_errors_count": 0,
            "duration_delta_audio_video_ms": 2.0,
        },
        transition_plan=plan,
    )
    assert status == AuditStatus.PASS
    assert len(reports) == 5
    assert AuditType.TRANSITION_AUDIO in reports


def test_audit_transition_audio_skips_hard_cut_and_split_edits(monkeypatch, tmp_path):
    """VEAS-04 #9: Mixed TransitionPlan with hard_cut/j_cut/l_cut without SFX passes QC."""
    from veas.engine.qc.transition_audio import audit_transition_audio
    from veas.models.creative import TransitionDirective, TransitionPlan

    plan = TransitionPlan(
        task_id="QC-MIXED-04",
        enabled=True,
        editorial_mode="auto",
        directives=[
            TransitionDirective(
                from_segment_id="s0",
                to_segment_id="s1",
                edit_type="hard_cut",
                duration_sec=0.0,
                offset_sec=3.0,
            ),
            TransitionDirective(
                from_segment_id="s1",
                to_segment_id="s2",
                edit_type="j_cut",
                duration_sec=0.0,
                offset_sec=6.0,
                audio_lead_sec=0.8,
            ),
            TransitionDirective(
                from_segment_id="s2",
                to_segment_id="s3",
                edit_type="l_cut",
                duration_sec=0.0,
                offset_sec=9.0,
                audio_linger_sec=0.7,
            ),
        ],
        total_overlap_sec=0.0,
        effective_duration_sec=12.0,
    )
    report = audit_transition_audio(tmp_path / "dummy.mp4", "QC-MIXED-04", plan)
    assert report.status == AuditStatus.PASS
    assert report.measured_metrics["transitions_checked"] == 0


def test_veas06_loudness_audit_social_reel_punchy() -> None:
    """VEAS-06 #11: audit_loudness validates -8.0 LUFS for social_reel_punchy vs -14.0 default."""
    from pathlib import Path

    from veas.engine.qc.loudness import audit_loudness
    from veas.models.qc import AuditStatus

    ebur_out = """
    Summary:
      Integrated loudness:
        I:         -8.1 LUFS
      Loudness range:
        LRA:        5.5 LU
      True peak:
        Peak:      -1.2 dBFS
    """
    res_punchy = audit_loudness(
        Path("reel.mp4"),
        task_id="LOOK01-QC",
        mock_output=ebur_out,
        preset_name="social_reel_punchy",
    )
    assert res_punchy.status == AuditStatus.PASS
    assert res_punchy.threshold_metrics["target_lufs"] == -8.0

    res_default = audit_loudness(
        Path("reel.mp4"),
        task_id="LOOK01-QC-DEF",
        mock_output=ebur_out,
    )
    assert res_default.status == AuditStatus.FAIL
