"""Automated Quality Control remediation routing engine."""

from typing import Dict, Optional, Tuple

from veas.models.qc import AuditStatus, AuditType, QCAuditReport

# Remediation mapping from audit type to specialist agent and default corrective directive
REMEDIATION_MAP = {
    AuditType.AV_SYNC: (
        "veas-audiosync",
        "Re-run dual-window FFT cross-correlation and insert aresample=async=1 drift filter to correct lip-sync skew.",
    ),
    AuditType.LOUDNESS: (
        "veas-soundengineer",
        "Adjust loudnorm target to -14.0 LUFS and apply -1.5 dB pre-gain trim to eliminate True Peak clipping.",
    ),
    AuditType.COLOR: (
        "veas-colorist",
        "Apply dynamic range compression curve and limit input levels to 16-235 to eliminate illegal broadcast clipping.",
    ),
    AuditType.RENDER: (
        "veas-editor",
        "Re-compile timeline segment cuts at nearest IDR keyframe boundaries and verify -movflags +faststart container options.",
    ),
}


def resolve_remediation(
    qc_reports: Dict[AuditType, QCAuditReport],
) -> Optional[Tuple[str, str]]:
    """Inspect QC reports for failures and return the offending specialist agent and corrective instructions.

    Closed-Loop Quality Control Architecture:
        When the Quality Control Quartet detects failures, remediation routing maps the
        specific audit failure to the specialist agent responsible for that domain,
        providing deterministic corrective parameters:
        1. AV_SYNC (Priority 1) -> `veas-audiosync`: Re-align via FFT cross-correlation & `aresample=async=1`.
        2. LOUDNESS (Priority 2) -> `veas-soundengineer`: Adjust `loudnorm` target & apply pre-gain trim.
        3. COLOR (Priority 3) -> `veas-colorist`: Compress dynamic range & clamp to legal broadcast range (16-235).
        4. RENDER (Priority 4) -> `veas-editor`: Verify keyframe cut alignment & inject `-movflags +faststart`.

    Returns:
        (target_specialist_agent, corrective_directive) or None if all audits passed.
    """
    # Priority order for remediation: AV Sync -> Loudness -> Color -> Render
    priority_order = [
        AuditType.AV_SYNC,
        AuditType.LOUDNESS,
        AuditType.COLOR,
        AuditType.RENDER,
    ]

    for audit_type in priority_order:
        report = qc_reports.get(audit_type)
        if report and report.status == AuditStatus.FAIL:
            target_agent, default_directive = REMEDIATION_MAP[audit_type]
            directive = report.remediation_guidance or default_directive
            return target_agent, directive

    return None
