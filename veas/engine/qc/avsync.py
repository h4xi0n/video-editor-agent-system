"""Quality Control Quartet: Audio-Video Synchronization Auditor."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from veas.models.qc import AuditStatus, AuditType, AVSyncMetrics, QCAuditReport


def parse_packet_skew(ffprobe_packet_output: str) -> Tuple[float, int]:
    """Parse ffprobe packet lines to determine maximum AV presentation timestamp skew in ms and discontinuity count.

    PTS (Presentation Time Stamp) vs. DTS (Decoding Time Stamp):
        In compressed video containers utilizing bidirectional temporal prediction (B-frames),
        video packets are stored and decoded out of display order (DTS <= PTS). To evaluate
        perceptible lip-sync, this parser inspects presentation timestamps (pts_time).

    Skew and Discontinuity Calculation:
        1. Pairwise Skew: For synchronized streams, video and audio presentation times at
           sequential packet indices i should closely align. Skew is evaluated as:
               skew = |PTS_video[i] - PTS_audio[i]|
           The maximum skew across all aligned pairs is converted to milliseconds.
        2. Monotonicity Discontinuities: Stream PTS must strictly increase monotonically
           (PTS[i] >= PTS[i - 1]). Any negative delta (PTS[i] < PTS[i - 1]) signals dropped
           frames, corrupt container indexing, or non-monotonic timebase shifts.
    """
    v_pts: list[float] = []
    a_pts: list[float] = []

    # Lines like: codec_type=video pts_time=0.033333 or [PACKET] stream_index=0 pts_time=0.033333
    for line in ffprobe_packet_output.splitlines():
        line = line.strip()
        pts_match = re.search(r"pts_time=([-\d\.]+)", line)
        if not pts_match:
            continue
        try:
            pts = float(pts_match.group(1))
        except ValueError:
            continue

        if "video" in line or "stream_index=0" in line:
            v_pts.append(pts)
        elif "audio" in line or "stream_index=1" in line:
            a_pts.append(pts)

    if not v_pts or not a_pts:
        return 0.0, 0

    max_skew_sec = 0.0
    discontinuities = 0

    # Compare pairwise timestamps
    n_pairs = min(len(v_pts), len(a_pts))
    for i in range(n_pairs):
        skew = abs(v_pts[i] - a_pts[i])
        if skew > max_skew_sec:
            max_skew_sec = skew

    # Check for negative discontinuities in sequence
    for i in range(1, len(v_pts)):
        if v_pts[i] < v_pts[i - 1]:
            discontinuities += 1
    for i in range(1, len(a_pts)):
        if a_pts[i] < a_pts[i - 1]:
            discontinuities += 1

    return max_skew_sec * 1000.0, discontinuities


def audit_avsync(
    media_path: Path,
    task_id: str,
    tolerance_ms: float = 20.0,
    mock_output: Optional[str] = None,
) -> QCAuditReport:
    """Audit audio-video synchronization and timestamp skew against broadcast tolerances.

    Broadcast Standards Context:
        Lip-sync errors greater than +45ms (audio leads video) or -125ms (audio lags video)
        are perceptible to viewers (EBU R37 / ATSC IS-191). VEAS enforces a tight default
        tolerance of 20.0 ms (less than one 50/60 fps frame duration) with zero permitted
        packet discontinuities to ensure pristine broadcast-grade timeline cohesion.
    """
    if mock_output is not None:
        raw_output = mock_output
    else:
        ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
        try:
            cmd = [
                ffprobe_bin,
                "-v",
                "error",
                "-show_packets",
                "-show_entries",
                "packet=codec_type,pts_time,dts_time",
                str(media_path),
            ]
            raw_output = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
        except Exception as e:
            return QCAuditReport(
                task_id=task_id,
                audit_type=AuditType.AV_SYNC,
                status=AuditStatus.FAIL,
                measured_metrics={"error": str(e)},
                threshold_metrics={"skew_tolerance_ms": tolerance_ms},
                remediation_guidance="Could not execute ffprobe packet analysis. Ensure container is intact.",
            )

    max_skew_ms, discontinuities = parse_packet_skew(raw_output)

    is_pass = max_skew_ms <= tolerance_ms and discontinuities == 0
    status = AuditStatus.PASS if is_pass else AuditStatus.FAIL

    remediation = None
    if not is_pass:
        remediation = (
            f"Audio/video sync skew measured at {max_skew_ms:.1f}ms exceeds the {tolerance_ms:.1f}ms tolerance. "
            f"Discontinuities: {discontinuities}. "
            "Re-route to veas-audiosync to re-align acoustic tracks with aresample=async=1."
        )

    return QCAuditReport(
        task_id=task_id,
        audit_type=AuditType.AV_SYNC,
        status=status,
        measured_metrics=AVSyncMetrics(
            max_pts_skew_ms=max_skew_ms,
            skew_tolerance_ms=tolerance_ms,
            packet_discontinuities_count=discontinuities,
        ).model_dump(),
        threshold_metrics={"skew_tolerance_ms": tolerance_ms, "max_discontinuities": 0},
        remediation_guidance=remediation,
    )
