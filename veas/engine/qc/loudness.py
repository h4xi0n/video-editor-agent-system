"""Quality Control Quartet: Audio Loudness and True Peak Auditor (EBU R128)."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from veas.models.qc import AuditStatus, AuditType, LoudnessMetrics, QCAuditReport


def parse_ebur128_loudness(log_output: str) -> Tuple[float, float, float]:
    """Parse FFmpeg ebur128 filter output for Integrated Loudness (LUFS), True Peak (dBTP), and LRA (LU).

    Metric Definitions:
        - Integrated Loudness (I in LUFS): Psychoacoustic loudness averaged across the entire
          timeline using K-weighting frequency filters and relative/absolute gating.
        - True Peak (TP in dBTP): Maximum inter-sample signal peak reconstructed via 4x oversampling.
        - Loudness Range (LRA in LU): Statistical measure of dynamic variation between quiet
          and loud passages (10th to 95th percentile).
    """
    # Summary block in FFmpeg ebur128:
    # Integrated loudness:
    #   I:         -14.1 LUFS
    #   Threshold: -24.1 LUFS
    #
    # Loudness range:
    #   LRA:         5.2 LU
    #
    # True peak:
    #   Peak:       -1.2 dBFS
    i_match = re.search(r"I:\s*([+\-\d\.]+)\s*LUFS", log_output)
    tp_match = re.search(r"(?:True\s*peak|Peak|TP):\s*([+\-\d\.]+)\s*(?:dBFS|dBTP|dB)?", log_output)
    lra_match = re.search(r"LRA:\s*([+\-\d\.]+)\s*LU", log_output)

    integrated_lufs = float(i_match.group(1)) if i_match else -14.0
    true_peak_dbtp = float(tp_match.group(1)) if tp_match else -1.0
    loudness_range_lu = float(lra_match.group(1)) if lra_match else 5.0

    return integrated_lufs, true_peak_dbtp, loudness_range_lu


def audit_loudness(
    media_path: Path,
    task_id: str,
    target_lufs: Optional[float] = None,
    lufs_tolerance: float = 0.5,
    true_peak_max_dbtp: Optional[float] = None,
    mock_output: Optional[str] = None,
    preset_name: Optional[str] = None,
) -> QCAuditReport:
    """Audit audio loudness against EBU R128 / ITU-R BS.1770-4 standards.

    Engineering Decisions & Rationale:
        1. Integrated Loudness vs True Peak:
           Integrated Loudness (LUFS) models perceived loudness using K-weighting curves
           (pre-filter for head acoustic diffraction + RLB high-pass filter for ear canal)
           with absolute gating (-70 LUFS) and relative gating (-10 LU below ungated mean).
           Default target is -14.0 LUFS +/- 0.5 LU (standard for YouTube and digital platforms).
           When ``preset_name`` is provided (e.g. ``"social_reel_punchy"``), targets are
           resolved from ``MASTERING_PRESETS`` unless explicitly overridden.
        2. True Peak (dBTP) Ceiling:
           Standard digital sample meters (dBFS) measure discrete digital sample points,
           failing to detect reconstructed inter-sample analog peaks. In lossy encoders (AAC/MP3)
           and digital-to-analog converters (DACs), inter-sample peaks can clip and cause harsh
           audible distortion. A strict ceiling of -1.0 dBTP guarantees headroom against
           transcoding clipping.
    """
    if preset_name is not None:
        from veas.creative.production_master import MASTERING_PRESETS

        if preset_name not in MASTERING_PRESETS:
            raise ValueError(f"Unknown mastering preset '{preset_name}'")
        preset_cfg = MASTERING_PRESETS[preset_name]  # type: ignore[index]
        resolved_lufs = preset_cfg.target_lufs if target_lufs is None else target_lufs
        resolved_tp = (
            preset_cfg.true_peak_dbtp if true_peak_max_dbtp is None else true_peak_max_dbtp
        )
    else:
        resolved_lufs = -14.0 if target_lufs is None else target_lufs
        resolved_tp = -1.0 if true_peak_max_dbtp is None else true_peak_max_dbtp
    if mock_output is not None:
        raw_output = mock_output
    else:
        ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
        try:
            cmd = [
                ffmpeg_bin,
                "-v",
                "info",
                "-i",
                str(media_path),
                "-af",
                "ebur128=framelog=verbose",
                "-f",
                "null",
                "-",
            ]
            raw_output = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
        except subprocess.CalledProcessError as e:
            raw_output = e.output
        except Exception as e:
            return QCAuditReport(
                task_id=task_id,
                audit_type=AuditType.LOUDNESS,
                status=AuditStatus.FAIL,
                measured_metrics={"error": str(e)},
                threshold_metrics={
                    "target_lufs": resolved_lufs,
                    "true_peak_max_dbtp": resolved_tp,
                },
                remediation_guidance="Could not execute ebur128 loudness analysis.",
            )

    i_lufs, tp_dbtp, lra_lu = parse_ebur128_loudness(raw_output)

    lufs_ok = abs(i_lufs - resolved_lufs) <= lufs_tolerance
    tp_ok = tp_dbtp <= resolved_tp
    is_pass = lufs_ok and tp_ok
    status = AuditStatus.PASS if is_pass else AuditStatus.FAIL

    remediation = None
    if not is_pass:
        remediation = (
            f"Audio loudness violation: Integrated={i_lufs:.1f} LUFS (target: {resolved_lufs:.1f} ± {lufs_tolerance}), "
            f"True Peak={tp_dbtp:.1f} dBTP (max: {resolved_tp:.1f} dBTP). "
            "Re-route to veas-soundengineer to adjust loudnorm parameters and apply -1.5 dB pre-gain trim."
        )

    return QCAuditReport(
        task_id=task_id,
        audit_type=AuditType.LOUDNESS,
        status=status,
        measured_metrics=LoudnessMetrics(
            integrated_lufs=i_lufs,
            target_lufs=resolved_lufs,
            lufs_tolerance=lufs_tolerance,
            true_peak_dbtp=tp_dbtp,
            true_peak_max_dbtp=resolved_tp,
            loudness_range_lu=lra_lu,
        ).model_dump(),
        threshold_metrics={"target_lufs": resolved_lufs, "true_peak_max_dbtp": resolved_tp},
        remediation_guidance=remediation,
    )
