"""Quality Control Quartet: Orchestrator and aggregated reporting."""

import json
from pathlib import Path
from typing import Dict, Optional, Tuple

from veas.engine.qc.avsync import audit_avsync
from veas.engine.qc.color import audit_color
from veas.engine.qc.loudness import audit_loudness
from veas.engine.qc.render import audit_render
from veas.engine.qc.transition_audio import audit_transition_audio
from veas.models.creative import TransitionPlan
from veas.models.qc import AuditStatus, AuditType, QCAuditReport


def format_qc_markdown(report: QCAuditReport) -> str:
    """Format a single QC report into MAS-compliant markdown."""
    lines = [
        f"# QC Audit Report: {report.audit_type.value.upper()}",
        f"**Task ID**: {report.task_id}",
        f"**Status**: {report.status.value}",
        f"**Audit Type**: {report.audit_type.value}",
        f"**Timestamp**: {report.created_at.isoformat()}",
        "",
        "## Measured Metrics",
        "```json",
        json.dumps(report.measured_metrics, indent=2),
        "```",
        "",
        "## Thresholds",
        "```json",
        json.dumps(report.threshold_metrics, indent=2),
        "```",
    ]
    if report.remediation_guidance:
        lines.extend(
            [
                "",
                "## Remediation Guidance",
                f"> [!WARNING] {report.remediation_guidance}",
            ]
        )
    return "\n".join(lines) + "\n"


def run_qc_quartet(
    media_path: Path,
    task_id: str,
    qc_dir: Optional[Path] = None,
    mock_avsync: Optional[str] = None,
    mock_color: Optional[str] = None,
    mock_loudness: Optional[str] = None,
    mock_render: Optional[dict] = None,
    transition_plan: Optional[TransitionPlan] = None,
) -> Tuple[AuditStatus, Dict[AuditType, QCAuditReport]]:
    """Dispatch the Quality Control Quartet across candidate media.

    Runs AV Sync, Color Gamut, Loudness, and Render Integrity audits, plus the
    optional Earshot-style transition audio audit when `transition_plan` has active SFX.

    Returns:
        (overall_status, dict_of_reports)
    """
    target_qc_dir = qc_dir or Path(".veas/context/qc")
    target_qc_dir.mkdir(parents=True, exist_ok=True)

    reports: Dict[AuditType, QCAuditReport] = {}

    # 1. AV Sync
    rep_av = audit_avsync(media_path, task_id, mock_output=mock_avsync)
    reports[AuditType.AV_SYNC] = rep_av

    # 2. Color Gamut
    rep_color = audit_color(media_path, task_id, mock_output=mock_color)
    reports[AuditType.COLOR] = rep_color

    # 3. Loudness
    rep_loud = audit_loudness(media_path, task_id, mock_output=mock_loudness)
    reports[AuditType.LOUDNESS] = rep_loud

    # 4. Render Integrity
    rep_render = audit_render(media_path, task_id, mock_data=mock_render)
    reports[AuditType.RENDER] = rep_render

    # 5. Optional Earshot Transition Audio QC (when transition_plan has active SFX)
    if (
        transition_plan is not None
        and transition_plan.enabled
        and any(d.sfx is not None and d.sfx.preset != "none" for d in transition_plan.directives)
    ):
        rep_trans_audio = audit_transition_audio(
            media_path,
            task_id,
            transition_plan,
            mock_loudness=mock_loudness,
        )
        reports[AuditType.TRANSITION_AUDIO] = rep_trans_audio

    # Write individual reports to markdown files
    for audit_type, rep in reports.items():
        report_file = target_qc_dir / f"{task_id}-{audit_type.value}.md"
        report_file.write_text(format_qc_markdown(rep), encoding="utf-8")

    # Determine aggregated status
    statuses = [r.status for r in reports.values()]
    if AuditStatus.FAIL in statuses:
        overall_status = AuditStatus.FAIL
    elif AuditStatus.WARNING in statuses:
        overall_status = AuditStatus.WARNING
    else:
        overall_status = AuditStatus.PASS

    return overall_status, reports
