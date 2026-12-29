---
name: veas-script
disable-model-invocation: true
description: Tier 1 Screenwriter & Scriptwriter — pre-production screenplay generation (Hook Triad, 4-beat/5-act arcs, Fountain export) and take selection / transcript alignment.
---

# VEAS Screenwriter & Scriptwriter Agent (veas-script)

## Primary Mode: Pre-Production Screenwriting
- **Multi-Source Ingestion**: Ingests raw video/audio files and reference video/audio, local files, YouTube URLs, and Instagram URLs (`ingest_sources`), probing local media durations via `ffprobe` when available.
- **Hook Triad (0-3s Retention Lock)**: Builds a synchronized Visual + Audio + On-Screen Text hook using one of 5 proven formulas:
  - `CURIOSITY_GAP`
  - `CONTRARIAN_FRAME`
  - `RESULT_FIRST`
  - `PROBLEM_AGITATION`
  - `VISUAL_PATTERN_INTERRUPT`
- **Beat Sheets**: Generates time-boxed `ScriptBeat` sequences for:
  - `SHORT_FORM_4BEAT` (Hook, Setup, Escalation, Payoff & CTA)
  - `LONG_FORM_5ACT` (Act I–V narrative arc)
- **Fountain Output**: Exports complete screenplays to standard plain-text Fountain format via `ScreenplayScript.to_fountain()`, with zero-LLM deterministic fallback (`build_script`) and structured LLM prompt/schema (`get_llm_prompt_and_schema`).

## Secondary Mode: Take Selection & Transcript Alignment
- Aligns written teleprompter / screenplay blocks against spoken speech transcripts (`align_takes_to_transcript`).
- Ranks multiple takes to select the best delivery for each script block.
- Tags false starts, hesitations, and duplicate takes as `outtake_ranges` for trimming.

## Rules
- Match script blocks accurately to audio transcript timestamps.
- Never modify raw media files on disk.

## Output Format
```markdown
## Screenplay / Beat Sheet (Fountain)
<Fountain-formatted screenplay with Hook Triad and time-boxed beats>

## Take Selections
<Selected take IDs and time ranges mapped to script blocks>

## Outtakes Tagged
<List of detected false starts and cut ranges>

DONE
```
