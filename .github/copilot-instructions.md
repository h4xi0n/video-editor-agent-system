# GitHub Copilot Instructions — VEAS

Follow `AGENTS.md` for the Video Editor Agent System (VEAS) 6-tier post-production architecture.

- **Models:** All domain models in `veas/models/` use frozen Pydantic v2 (`ConfigDict(frozen=True, extra="forbid")`).
- **Engines:** `veas/creative/slowmo_master.py` (`SlowMoMaster`), `veas/creative/storyline_engine.py` (`StorylineEngine`), `veas/creative/transitions_engine.py` (`TransitionsEngine`), `veas/creative/effects_engine.py` (`EffectsEngine`), `veas/creative/crop_analyzer.py` (`CropAnalyzer`), `veas/creative/photo_engine.py` (`PhotoToVideoEngine`), `veas/creative/overlay_engine.py` (`OverlayEngine`), `veas/creative/production_master.py` (`ProductionMaster`), and `veas/engine/filtergraph.py` (`compile_timeline_filtergraph`, `build_atempo_chain`).
- **CLI:** `veas detect-slowmo`, `veas build-storyline`, `veas plan-transitions`, `veas plan-effects`, `veas analyze-crop`, `veas plan-photos`, `veas plan-overlays`, `veas master-plan`, `veas analyze-reference`, `veas probe`, `veas qc`.
- **Verification:** Run `pytest tests/ -v` and `ruff check veas tests`.
