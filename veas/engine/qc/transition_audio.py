"""Earshot-style Quality Control auditor for transition SFX sync, collisions, and peak headroom."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from veas.engine.audio_sync import extract_mono_waveform
from veas.engine.qc.loudness import audit_loudness
from veas.models.creative import TransitionPlan
from veas.models.qc import (
    AuditStatus,
    AuditType,
    QCAuditReport,
    TransitionAudioQCMetrics,
)


def _count_window_collisions(windows: List[Tuple[float, float]]) -> int:
    """Count overlapping SFX windows sorted by start timestamp."""
    if len(windows) < 2:
        return 0
    ordered = sorted(windows, key=lambda w: (w[0], w[1]))
    collisions = 0
    prev_end = ordered[0][1]
    for start, end in ordered[1:]:
        if start < prev_end - 1e-6:
            collisions += 1
        prev_end = max(prev_end, end)
    return collisions


def _measure_peak_time_sec(
    waveform: np.ndarray,
    sample_rate: int,
    midpoint_sec: float,
    search_half_window_sec: float = 0.25,
) -> Optional[float]:
    """Locate the short-time RMS energy peak timestamp near `midpoint_sec`."""
    if waveform.size == 0 or sample_rate <= 0:
        return None

    start_idx = max(0, int(round((midpoint_sec - search_half_window_sec) * sample_rate)))
    end_idx = min(waveform.size, int(round((midpoint_sec + search_half_window_sec) * sample_rate)))
    if end_idx <= start_idx:
        return None

    segment = np.abs(waveform[start_idx:end_idx].astype(np.float64))
    if segment.size == 0 or float(np.max(segment)) <= 1e-7:
        return None

    # 10 ms boxcar RMS envelope smooths sample-level oscillations while preserving <5 ms precision
    win_samples = max(1, min(segment.size, int(round(0.010 * sample_rate))))
    kernel = np.ones(win_samples, dtype=np.float64) / float(win_samples)
    energy = np.convolve(segment * segment, kernel, mode="same")
    peak_local_idx = int(np.argmax(energy))
    return (start_idx + peak_local_idx) / float(sample_rate)


def audit_transition_audio(
    media_path: Path,
    task_id: str,
    transition_plan: TransitionPlan,
    *,
    sync_tolerance_ms: float = 40.0,
    true_peak_max_dbtp: float = -1.0,
    sample_rate: int = 16000,
    mock_loudness: Optional[str] = None,
) -> QCAuditReport:
    """Audit rendered transition SFX for frame-exact sync, window collisions, and true peak.

    Only `edit_type == "transition"` directives with active SFX specs are audited;
    `hard_cut`, `j_cut`, and `l_cut` boundaries are skipped.
    """
    sfx_directives = [
        d
        for d in transition_plan.directives
        if d.edit_type == "transition" and d.sfx is not None and d.sfx.preset != "none"
    ]
    if not sfx_directives:
        metrics = TransitionAudioQCMetrics(
            transitions_checked=0,
            max_sync_error_ms=0.0,
            sync_tolerance_ms=sync_tolerance_ms,
            collisions_count=0,
            true_peak_dbtp=-14.0,
            true_peak_max_dbtp=true_peak_max_dbtp,
        )
        return QCAuditReport(
            task_id=task_id,
            audit_type=AuditType.TRANSITION_AUDIO,
            status=AuditStatus.PASS,
            measured_metrics=metrics.model_dump(),
            threshold_metrics={
                "sync_tolerance_ms": sync_tolerance_ms,
                "max_collisions": 0,
                "true_peak_max_dbtp": true_peak_max_dbtp,
            },
        )

    windows: List[Tuple[float, float]] = []
    midpoints: List[float] = []
    for d in sfx_directives:
        assert d.sfx is not None
        midpoint = d.offset_sec + (d.duration_sec * 0.5)
        midpoints.append(midpoint)
        win_start = max(0.0, midpoint - d.sfx.peak_offset_sec)
        win_end = win_start + d.sfx.duration_sec
        windows.append((win_start, win_end))

    collisions_count = _count_window_collisions(windows)

    waveform = extract_mono_waveform(media_path, sample_rate=sample_rate)
    max_sync_error_ms = 0.0
    missing_peak = False
    for midpoint in midpoints:
        peak_sec = _measure_peak_time_sec(waveform, sample_rate, midpoint)
        if peak_sec is None:
            missing_peak = True
            max_sync_error_ms = max(max_sync_error_ms, 999.0)
        else:
            err_ms = abs(peak_sec - midpoint) * 1000.0
            max_sync_error_ms = max(max_sync_error_ms, err_ms)

    loud_report = audit_loudness(
        media_path,
        task_id,
        true_peak_max_dbtp=true_peak_max_dbtp,
        mock_output=mock_loudness,
    )
    true_peak_dbtp = float(loud_report.measured_metrics.get("true_peak_dbtp", 0.0))

    reasons: List[str] = []
    if missing_peak:
        reasons.append("No detectable transition SFX energy peak near planned midpoint(s)")
    if max_sync_error_ms > sync_tolerance_ms:
        reasons.append(
            f"Transition SFX peak desync {max_sync_error_ms:.1f}ms > {sync_tolerance_ms:.1f}ms"
        )
    if collisions_count > 0:
        reasons.append(f"Detected {collisions_count} overlapping transition SFX window(s)")
    if true_peak_dbtp > true_peak_max_dbtp:
        reasons.append(
            f"True peak {true_peak_dbtp:.2f} dBTP exceeds {true_peak_max_dbtp:.2f} dBTP ceiling"
        )

    status = AuditStatus.FAIL if reasons else AuditStatus.PASS
    metrics = TransitionAudioQCMetrics(
        transitions_checked=len(sfx_directives),
        max_sync_error_ms=round(max_sync_error_ms, 3),
        sync_tolerance_ms=sync_tolerance_ms,
        collisions_count=collisions_count,
        true_peak_dbtp=round(true_peak_dbtp, 3),
        true_peak_max_dbtp=true_peak_max_dbtp,
    )

    return QCAuditReport(
        task_id=task_id,
        audit_type=AuditType.TRANSITION_AUDIO,
        status=status,
        measured_metrics=metrics.model_dump(),
        threshold_metrics={
            "sync_tolerance_ms": sync_tolerance_ms,
            "max_collisions": 0,
            "true_peak_max_dbtp": true_peak_max_dbtp,
        },
        remediation_guidance="; ".join(reasons) if reasons else None,
    )
