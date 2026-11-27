# GitHub Copilot Instructions — VEAS

Follow `AGENTS.md` for the Video Editor Agent System (VEAS) 6-tier post-production architecture.

- **Models:** All domain models in `veas/models/` use frozen Pydantic v2 (`ConfigDict(frozen=True, extra="forbid")`).
- **Engines:** `veas/creative/slowmo_master.py` (`SlowMoMaster`), `veas/creative/storyline_engine.py` (`StorylineEngine`), and `veas/engine/filtergraph.py` (`compile_timeline_filtergraph`, `build_atempo_chain`).
- **CLI:** `veas detect-slowmo`, `veas build-storyline`, `veas analyze-reference`, `veas probe`, `veas qc`.
- **Verification:** Run `pytest tests/ -v` and `ruff check veas tests`.
