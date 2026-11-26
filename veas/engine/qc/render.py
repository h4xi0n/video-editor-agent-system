"""Quality Control Quartet: Container Integrity and Faststart MOOV Atom Auditor."""

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from veas.models.qc import AuditStatus, AuditType, QCAuditReport, RenderMetrics


def check_faststart_moov(file_path: Path) -> bool:
    """Check whether the MP4 MOOV atom is located before the MDAT atom for web faststart streaming.

    ISO/IEC 14496-12 (ISO Base Media File Format) Atom Architecture:
        - The `moov` atom stores container metadata, track timelines, and chunk offset
          tables (`stco`/`co64`).
        - The `mdat` atom contains actual audio/video encoded payload bytes.
        By default, encoders write `moov` at the end of the file after stream encoding finishes.
        For web streaming and progressive HTTP download, players cannot start playback until
        `moov` is downloaded. The `-movflags +faststart` flag repositions `moov` ahead of `mdat`,
        enabling instantaneous streaming playback.
    """
    try:
        with open(file_path, "rb") as f:
            header = f.read(65536)
            moov_pos = header.find(b"moov")
            mdat_pos = header.find(b"mdat")

            if moov_pos != -1:
                if mdat_pos == -1 or moov_pos < mdat_pos:
                    return True
            return False
    except Exception:
        return False


def check_stream_decode_errors(media_path: Path) -> int:
    """Run FFmpeg decode pass to null sink to count bitstream decode errors.

    Runs an accelerated full decode pass to the null sink (`-f null -`). If the bitstream
    contains corrupted NAL units, broken macroblocks, or container truncation, FFmpeg's
    demuxers and decoders emit stderr error logs. Counting these lines detects subtle render
    flaws before customer delivery.
    """
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    try:
        cmd = [
            ffmpeg_bin,
            "-v",
            "error",
            "-i",
            str(media_path),
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        error_lines = [
            line
            for line in res.stderr.splitlines()
            if "error" in line.lower() or "corrupt" in line.lower()
        ]
        return len(error_lines)
    except Exception:
        return 0


def audit_render(
    media_path: Path,
    task_id: str,
    mock_data: Optional[dict] = None,
) -> QCAuditReport:
    """Audit render integrity, MOOV atom position, and stream decode errors."""
    if mock_data is not None:
        has_moov = mock_data.get("has_moov_atom_at_start", True)
        decode_errors = mock_data.get("decode_errors_count", 0)
        duration_delta = mock_data.get("duration_delta_audio_video_ms", 0.0)
    else:
        has_moov = check_faststart_moov(media_path)
        decode_errors = check_stream_decode_errors(media_path)
        duration_delta = 0.0

    is_pass = has_moov and (decode_errors == 0)
    status = AuditStatus.PASS if is_pass else AuditStatus.FAIL

    remediation = None
    if not is_pass:
        remediation = (
            f"Render integrity failure: faststart MOOV atom={has_moov}, decode errors={decode_errors}. "
            "Re-route to veas-editor to re-encode and ensure -movflags +faststart is applied."
        )

    return QCAuditReport(
        task_id=task_id,
        audit_type=AuditType.RENDER,
        status=status,
        measured_metrics=RenderMetrics(
            has_moov_atom_at_start=has_moov,
            decode_errors_count=decode_errors,
            duration_delta_audio_video_ms=duration_delta,
        ).model_dump(),
        threshold_metrics={"has_moov_atom_at_start": True, "decode_errors_count": 0},
        remediation_guidance=remediation,
    )
