"""Unit tests for Pydantic v2 domain models and schema validation contracts."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from veas.models import (
    AuditStatus,
    AuditType,
    AVSyncMetrics,
    ColorGamutMetrics,
    ColorGradeSpec,
    ExecutionMode,
    ExecutionModeFlag,
    HandoffBrief,
    LoudnessMetrics,
    MediaProbeManifest,
    QCAuditReport,
    RenderMetrics,
    TimelineEDL,
    VideoSegment,
    export_schemas,
)


def test_probe_manifest_roundtrip(sample_probe_manifest):
    """Scenario 1: Validate lossless JSON serialization roundtrip for MediaProbeManifest."""
    json_str = sample_probe_manifest.model_dump_json()
    data = json.loads(json_str)

    reconstructed = MediaProbeManifest.model_validate(data)
    assert reconstructed.file_path == sample_probe_manifest.file_path
    assert reconstructed.duration_sec == sample_probe_manifest.duration_sec
    assert len(reconstructed.video_streams) == 1
    assert reconstructed.video_streams[0].width == 1920
    assert reconstructed.video_streams[0].frame_rate == "60/1"
    assert len(reconstructed.audio_streams) == 1
    assert reconstructed.audio_streams[0].sample_rate == 48000


def test_segment_invalid_boundaries():
    """Scenario 2: Reject VideoSegment where out_point_sec <= in_point_sec."""
    # Out point equal to in point
    with pytest.raises(ValidationError) as exc1:
        VideoSegment(
            segment_id="bad_01",
            source_path=Path("test.mp4"),
            in_point_sec=10.0,
            out_point_sec=10.0,
        )
    assert "must be strictly greater than" in str(exc1.value)

    # Out point less than in point
    with pytest.raises(ValidationError) as exc2:
        VideoSegment(
            segment_id="bad_02",
            source_path=Path("test.mp4"),
            in_point_sec=15.0,
            out_point_sec=5.0,
        )
    assert "must be strictly greater than" in str(exc2.value)


def test_stream_copy_with_filters_rejected():
    """Scenario 3: Reject TimelineEDL having STREAM_COPY segments when filters are active."""
    # STREAM_COPY with color grade active
    with pytest.raises(ValidationError) as exc:
        TimelineEDL(
            task_id="TEST-FAIL",
            segments=[
                VideoSegment(
                    segment_id="seg_01",
                    source_path=Path("clip.mp4"),
                    in_point_sec=0.0,
                    out_point_sec=5.0,
                    execution_mode=ExecutionMode.STREAM_COPY,
                )
            ],
            color_grade=ColorGradeSpec(contrast=1.2),
        )
    assert "FRAME_ACCURATE" in str(exc.value)


def test_empty_segments_rejected():
    """Edge Case: Reject TimelineEDL with empty segment list."""
    with pytest.raises(ValidationError) as exc:
        TimelineEDL(
            task_id="EMPTY",
            segments=[],
        )
    assert "at least one VideoSegment" in str(exc.value)


def test_edl_serialization_full(sample_edl):
    """Scenario 4: Validate TimelineEDL serialization with multi-segment cuts, speed, bed, and LUT."""
    dumped_json = sample_edl.model_dump_json()
    parsed = json.loads(dumped_json)

    loaded = TimelineEDL.model_validate(parsed)
    assert loaded.task_id == "VEAS-01"
    assert len(loaded.segments) == 2
    assert loaded.color_grade is not None
    assert loaded.color_grade.contrast == 1.1
    assert loaded.audio_bed is not None
    assert loaded.audio_bed.ducking_enabled is True
    assert loaded.subtitles is not None
    assert loaded.subtitles.burn_in is True


def test_qc_metrics_schemas():
    """Scenario 5: Validate QCAuditReport, AVSyncMetrics, ColorGamutMetrics, LoudnessMetrics, RenderMetrics."""
    av_metrics = AVSyncMetrics(
        max_pts_skew_ms=12.5, skew_tolerance_ms=20.0, packet_discontinuities_count=0
    )
    rep_av = QCAuditReport(
        task_id="QC-01",
        audit_type=AuditType.AV_SYNC,
        status=AuditStatus.PASS,
        measured_metrics=av_metrics.model_dump(),
        threshold_metrics={"skew_tolerance_ms": 20.0},
    )
    assert rep_av.status == AuditStatus.PASS
    assert rep_av.measured_metrics["max_pts_skew_ms"] == 12.5

    color_metrics = ColorGamutMetrics(
        highlight_clipping_ratio=0.001,
        shadow_crushing_ratio=0.002,
        clipping_tolerance_ratio=0.005,
    )
    assert color_metrics.highlight_clipping_ratio < color_metrics.clipping_tolerance_ratio

    loud_metrics = LoudnessMetrics(
        integrated_lufs=-14.0,
        target_lufs=-14.0,
        lufs_tolerance=0.5,
        true_peak_dbtp=-1.2,
        true_peak_max_dbtp=-1.0,
        loudness_range_lu=5.5,
    )
    assert loud_metrics.true_peak_dbtp < loud_metrics.true_peak_max_dbtp

    render_metrics = RenderMetrics(
        has_moov_atom_at_start=True,
        decode_errors_count=0,
        duration_delta_audio_video_ms=10.0,
    )
    assert render_metrics.has_moov_atom_at_start is True


def test_handoff_brief_schema():
    """Scenario 6: Validate HandoffBrief schema with zero-token boolean flags."""
    brief = HandoffBrief(
        task_id="VEAS-ROUTE",
        mode=ExecutionModeFlag.FULL,
        tier="tier3",
        target_agent="veas-audiosync",
        goal="Synchronize studio acoustic track",
        deliverable="Synced EDL",
        audio_sync=True,
        color_grade=True,
        sidechain_ducking=True,
    )
    assert brief.audio_sync is True
    assert brief.color_grade is True
    assert brief.sidechain_ducking is True
    assert brief.vertical_reframe is False

    dumped = json.loads(brief.model_dump_json())
    reconstructed = HandoffBrief.model_validate(dumped)
    assert reconstructed.task_id == "VEAS-ROUTE"
    assert reconstructed.audio_sync is True


def test_export_schemas(tmp_path):
    """Scenario 7: Execute export_schemas() and verify generated JSON Schema draft-07 files."""
    schema_dir = tmp_path / "schemas"
    exported_files = export_schemas(output_dir=schema_dir)

    assert len(exported_files) >= 6
    expected_names = [
        "MediaProbeManifest.schema.json",
        "CreativeTreatment.schema.json",
        "TimelineEDL.schema.json",
        "QCAuditReport.schema.json",
        "RenderManifest.schema.json",
        "HandoffBrief.schema.json",
    ]
    for expected in expected_names:
        target_file = schema_dir / expected
        assert target_file.exists()
        schema_json = json.loads(target_file.read_text(encoding="utf-8"))
        assert "properties" in schema_json or "$defs" in schema_json


def test_color_grade_spec_lut_defaults_and_bounds():
    """VEAS-06 #1: ColorGradeSpec defaults and bounds for lut_intensity and lut_interp."""
    cg = ColorGradeSpec()
    assert cg.lut_intensity == 1.0
    assert cg.lut_interp == "tetrahedral"

    cg_custom = ColorGradeSpec(lut_intensity=0.65, lut_interp="trilinear")
    assert cg_custom.lut_intensity == 0.65
    assert cg_custom.lut_interp == "trilinear"

    with pytest.raises(ValidationError):
        ColorGradeSpec(lut_intensity=-0.1)

    with pytest.raises(ValidationError):
        ColorGradeSpec(lut_intensity=1.1)

    with pytest.raises(ValidationError):
        ColorGradeSpec(lut_interp="cubic")  # type: ignore[arg-type]
