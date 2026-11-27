# Claude Code Instructions — VEAS

This repository uses `AGENTS.md` as the single source of truth for the Video Editor Agent System (VEAS) 6-tier post-production pipeline.

- Read `AGENTS.md` for architecture, CLI commands (`veas`, `veas-lite`, `veas detect-slowmo`, `veas build-storyline`, `veas plan-transitions`, `veas plan-effects`, `veas analyze-crop`, `veas plan-photos`, `veas plan-overlays`, `veas master-plan`), and zero-token routing.
- Specialist agent instructions are located in `skills/*/SKILL.md`.
- Map subagent invocations (`Task` tool) to the corresponding `veas-*` skill in `skills/`.
- All domain models in `veas/models/` are frozen Pydantic v2 models (`extra="forbid"`).
- Run `pytest tests/ -v` and `ruff check veas tests` after making changes.
