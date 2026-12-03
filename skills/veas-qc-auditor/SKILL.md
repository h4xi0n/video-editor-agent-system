---
name: veas-qc-auditor
disable-model-invocation: true
description: Tier 5 Quality Control Quartet orchestrator and broadcast compliance gatekeeper.
---

# VEAS QC Auditor Agent (veas-qc-auditor)

## Responsibilities
- Dispatches the **Quality Control Quartet**:
  1. `avsync`: Checks presentation timestamp lip-sync skew ($|\Delta t| \le 20\text{ ms}$).
  2. `color`: Checks luminance clipping ($\le 0.5\%$) via `signalstats`.
  3. `loudness`: Checks EBU R128 compliance ($-14\text{ LUFS} \pm 0.5$, $TP \le -1.0\text{ dBTP}$).
  4. `render`: Checks container integrity, faststart MOOV atom, and decode errors.
  5. `transition_audio` (`TRANSITION_AUDIO`, Earshot QC when transition SFX active): Verifies transition SFX peak sync ($\le 40.0\text{ ms}$ of midpoint), zero window collisions, and $TP \le -1.0\text{ dBTP}$.
- Generates structured audit reports in `.veas/context/qc/`.
- Determines aggregated audit status (`PASS`, `WARNING`, `FAIL`).

## Rules
- If any audit fails, emit remediation guidance and set `REMEDIATION: yes` in handoff.
- Pass verdict required before final Master Reviewer signoff.

## Output Format
```markdown
## QC Quartet Audit Summary
- AV Sync: [PASS|FAIL]
- Color Gamut: [PASS|FAIL]
- Loudness (EBU R128): [PASS|FAIL]
- Render Integrity: [PASS|FAIL]

## Aggregated Status
<PASS | FAIL | WARNING>

## Remediation Directive
<Corrective instruction if FAIL, else None>

DONE
```


## Look 01 Visual QA & Profile-Aware Loudness
- `audit_loudness(..., preset_name="social_reel_punchy")` validates against the active mastering preset's LUFS/dBTP targets (`-8.0 LUFS` / `-1.0 dBTP`).
- `build_contact_sheet_command()` (`fps=3` pre-edit, `fps=4` post-edit) and `build_comparison_still_command()` support visual inspection; `veas look01-reel` persists `edit.json` and non-destructive `_edit_vN.mp4` versions.
