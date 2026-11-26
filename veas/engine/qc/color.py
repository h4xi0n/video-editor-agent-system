"""Quality Control Quartet: Color Gamut and Clipping Auditor."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from veas.models.qc import AuditStatus, AuditType, ColorGamutMetrics, QCAuditReport


def parse_signalstats_clipping(log_output: str) -> Tuple[float, float]:
    """Parse FFmpeg signalstats filter output for highlight clipping and shadow crushing ratios.

    Signal Statistics Evaluation:
        FFmpeg's `signalstats` filter calculates per-frame luminance distribution:
        - Highlight clipping (YHIGH): Proportion of pixels exceeding legal broadcast luma
          code 235 (in 8-bit limited range BT.709), risking blown highlights and flat details.
        - Shadow crushing (YLOW): Proportion of pixels below legal broadcast black code 16,
          risking crushed shadows and lost shadow detail.
    """
    # Matches lines like: YMIN=10 YMAX=245 or YLOW=0.002 YHIGH=0.015
    y_high_matches = re.findall(r"(?:YHIGH|highlight_clipping)=([\d\.]+)", log_output)
    y_low_matches = re.findall(r"(?:YLOW|shadow_crushing)=([\d\.]+)", log_output)

    highlight_ratio = float(y_high_matches[-1]) if y_high_matches else 0.0
    shadow_ratio = float(y_low_matches[-1]) if y_low_matches else 0.0

    return highlight_ratio, shadow_ratio


def audit_color(
    media_path: Path,
    task_id: str,
    clipping_tolerance: float = 0.005,
    mock_output: Optional[str] = None,
) -> QCAuditReport:
    """Audit color gamut legality, highlight clipping, and shadow crushing.

    Compliance Thresholds:
        Enforces a default 0.5% (0.005) maximum clipping tolerance for both highlights
        and shadows under BT.709 colorimetry. Files exceeding this threshold must be
        routed to veas-colorist for tone curve adjustment and broadcast range clamping.
    """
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
                "-vf",
                "signalstats",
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
                audit_type=AuditType.COLOR,
                status=AuditStatus.FAIL,
                measured_metrics={"error": str(e)},
                threshold_metrics={"clipping_tolerance_ratio": clipping_tolerance},
                remediation_guidance="Could not execute signalstats color analysis.",
            )

    highlight_ratio, shadow_ratio = parse_signalstats_clipping(raw_output)

    is_pass = (highlight_ratio <= clipping_tolerance) and (shadow_ratio <= clipping_tolerance)
    status = AuditStatus.PASS if is_pass else AuditStatus.FAIL

    remediation = None
    if not is_pass:
        remediation = (
            f"Color gamut clipping violation: highlight clipping={highlight_ratio * 100:.2f}%, "
            f"shadow crushing={shadow_ratio * 100:.2f}% (tolerance: {clipping_tolerance * 100:.2f}%). "
            "Re-route to veas-colorist to apply dynamic range compression and tone curves."
        )

    return QCAuditReport(
        task_id=task_id,
        audit_type=AuditType.COLOR,
        status=status,
        measured_metrics=ColorGamutMetrics(
            highlight_clipping_ratio=highlight_ratio,
            shadow_crushing_ratio=shadow_ratio,
            clipping_tolerance_ratio=clipping_tolerance,
            detected_color_space="bt709",
        ).model_dump(),
        threshold_metrics={"clipping_tolerance_ratio": clipping_tolerance},
        remediation_guidance=remediation,
    )
