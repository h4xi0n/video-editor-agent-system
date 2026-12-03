"""Unit tests for coordinator zero-token routing, state machine transitions, remediation, and crash recovery."""

from veas.core.coordinator import (
    CoordinatorStateMachine,
    evaluate_routing_predicates,
)
from veas.core.handoff_io import read_handoff, write_handoff
from veas.core.remediation import resolve_remediation
from veas.models.handoff import (
    ExecutionModeFlag,
    HandoffBrief,
    ModelClass,
    SpawnStatus,
)
from veas.models.qc import AuditStatus, AuditType, QCAuditReport


def test_handoff_io_roundtrip(tmp_path):
    """Scenario 42: Read and write .veas/handoffs/{TASK_ID}.md; verify YAML roundtrip."""
    brief = HandoffBrief(
        task_id="IO-TEST",
        mode=ExecutionModeFlag.FULL,
        tier="tier3",
        target_agent="veas-editor",
        spawn_status=SpawnStatus.SPAWNED,
        model_class=ModelClass.NORMAL,
        goal="Assemble cuts",
        docs=["doc1.md", "doc2.md"],
        context=["context1", "context2"],
        deliverable="TimelineEDL",
        next_agent="veas-colorist",
        audio_sync=True,
        color_grade=True,
    )
    file_path = tmp_path / "IO-TEST.md"
    write_handoff(brief, file_path)
    assert file_path.exists()

    loaded = read_handoff(file_path)
    assert loaded.task_id == "IO-TEST"
    assert loaded.mode == ExecutionModeFlag.FULL
    assert loaded.tier == "tier3"
    assert loaded.target_agent == "veas-editor"
    assert loaded.audio_sync is True
    assert loaded.color_grade is True
    assert loaded.sidechain_ducking is False
    assert len(loaded.docs) == 2
    assert len(loaded.context) == 2


def test_route_audio_sync():
    """Scenario 43: Zero-token predicate routing: AUDIO_SYNC: yes routes to veas-audiosync."""
    brief = HandoffBrief(
        task_id="SYNC-TEST",
        target_agent="veas-coordinator",
        goal="Sync test",
        deliverable="Done",
        audio_sync=True,
    )
    target = evaluate_routing_predicates(brief)
    assert target == "veas-audiosync"


def test_route_color_grade():
    """Scenario 44: Zero-token predicate routing: COLOR_GRADE: yes routes to veas-colorist."""
    brief = HandoffBrief(
        task_id="COLOR-TEST",
        target_agent="veas-coordinator",
        goal="Color test",
        deliverable="Done",
        color_grade=True,
    )
    target = evaluate_routing_predicates(brief)
    assert target == "veas-colorist"


def test_route_sidechain_duck():
    """Scenario 45: Zero-token predicate routing: SIDECHAIN_DUCK: yes routes to veas-soundengineer."""
    brief = HandoffBrief(
        task_id="DUCK-TEST",
        target_agent="veas-coordinator",
        goal="Duck test",
        deliverable="Done",
        sidechain_ducking=True,
    )
    target = evaluate_routing_predicates(brief)
    assert target == "veas-soundengineer"


def test_lifecycle_state_transitions(tmp_path):
    """Scenario 46: State machine lifecycle transitions: Tier 0 -> Tier 1 -> Tier 2 -> Tier 3 -> Tier 4 -> Tier 5 -> Tier 6."""
    machine = CoordinatorStateMachine(task_id="LIFE-01", workspace_root=tmp_path)
    assert machine.handoff.tier == "tier0"

    t1 = machine.transition_next_tier("veas-director")
    assert t1 == "tier1"

    t2 = machine.transition_next_tier("veas-ingest")
    assert t2 == "tier2"

    t3 = machine.transition_next_tier("veas-editor")
    assert t3 == "tier3"

    t4 = machine.transition_next_tier("veas-colorist")
    assert t4 == "tier4"

    t5 = machine.transition_next_tier("veas-render-executor")
    assert t5 == "tier5"

    t6 = machine.transition_next_tier("veas-master-reviewer")
    assert t6 == "tier6"

    t_done = machine.transition_next_tier("veas-publisher")
    assert t_done == "completed"


def test_remediation_avsync():
    """Scenario 47: Remediation loop: AV sync failure routes back to veas-audiosync with directive."""
    rep = QCAuditReport(
        task_id="REM-AV",
        audit_type=AuditType.AV_SYNC,
        status=AuditStatus.FAIL,
        measured_metrics={"max_pts_skew_ms": 45.0},
        threshold_metrics={"skew_tolerance_ms": 20.0},
        remediation_guidance="Re-run dual-window FFT cross-correlation with aresample=async=1.",
    )
    target_agent, directive = resolve_remediation({AuditType.AV_SYNC: rep})
    assert target_agent == "veas-audiosync"
    assert "aresample" in directive


def test_remediation_loudness():
    """Scenario 48: Remediation loop: Loudness True Peak failure routes back to veas-soundengineer with -1.5 dB trim."""
    rep = QCAuditReport(
        task_id="REM-LOUD",
        audit_type=AuditType.LOUDNESS,
        status=AuditStatus.FAIL,
        measured_metrics={"true_peak_dbtp": 0.5},
        threshold_metrics={"true_peak_max_dbtp": -1.0},
        remediation_guidance="Adjust loudnorm target to -14.0 LUFS and apply -1.5 dB pre-gain trim.",
    )
    target_agent, directive = resolve_remediation({AuditType.LOUDNESS: rep})
    assert target_agent == "veas-soundengineer"
    assert "-1.5 dB" in directive


def test_remediation_color():
    """Scenario 49: Remediation loop: Color clipping failure routes back to veas-colorist with curve compression."""
    rep = QCAuditReport(
        task_id="REM-COLOR",
        audit_type=AuditType.COLOR,
        status=AuditStatus.FAIL,
        measured_metrics={"highlight_clipping_ratio": 0.03},
        threshold_metrics={"clipping_tolerance_ratio": 0.005},
        remediation_guidance="Apply contrast compression curve and limit levels to 16-235.",
    )
    target_agent, directive = resolve_remediation({AuditType.COLOR: rep})
    assert target_agent == "veas-colorist"
    assert "contrast compression" in directive


def test_coordinator_crash_recovery(tmp_path):
    """Scenario 50: Re-instantiate coordinator from disk handoff state and resume at pending tier."""
    machine1 = CoordinatorStateMachine(task_id="CRASH-01", workspace_root=tmp_path)
    machine1.transition_next_tier("veas-director")
    machine1.transition_next_tier("veas-ingest")
    machine1.save()

    # Simulate crash and recovery
    recovered_machine = CoordinatorStateMachine.load_from_disk(
        workspace_root=tmp_path, task_id="CRASH-01"
    )
    assert recovered_machine.handoff.task_id == "CRASH-01"
    assert recovered_machine.handoff.tier == "tier2"
    assert recovered_machine.handoff.target_agent == "veas-ingest"


def test_route_veas02_slow_motion_and_storyline(tmp_path):
    """VEAS-02: Zero-token routing for slow_motion and storyline_build + transition forwarding."""
    slow_brief = HandoffBrief(
        task_id="SLOW-ROUTE",
        target_agent="veas-coordinator",
        goal="Detect slow motion",
        deliverable="SlowMotionPlan",
        slow_motion=True,
    )
    assert evaluate_routing_predicates(slow_brief) == "veas-slowmo-master"

    story_brief = HandoffBrief(
        task_id="STORY-ROUTE",
        target_agent="veas-coordinator",
        goal="Build storyline",
        deliverable="StorylinePlan",
        storyline_build=True,
    )
    assert evaluate_routing_predicates(story_brief) == "veas-storyteller"

    machine = CoordinatorStateMachine(task_id="FWD-02", workspace_root=tmp_path)
    machine.handoff = machine.handoff.model_copy(
        update={"slow_motion": True, "storyline_build": True}
    )
    machine.transition_next_tier("veas-storyteller")
    assert machine.handoff.slow_motion is True
    assert machine.handoff.storyline_build is True


def test_route_veas03_flags_and_handoff_roundtrip(tmp_path):
    """VEAS-03: Zero-token routing for transitions, effects, smart_crop + YAML roundtrip."""
    t_brief = HandoffBrief(
        task_id="TRANS-ROUTE",
        target_agent="veas-coordinator",
        goal="Plan transitions",
        deliverable="TransitionPlan",
        cinematic_transitions=True,
    )
    assert evaluate_routing_predicates(t_brief) == "veas-transitions"

    e_brief = HandoffBrief(
        task_id="FX-ROUTE",
        target_agent="veas-coordinator",
        goal="Plan effects",
        deliverable="EffectsPlan",
        cinematic_effects=True,
    )
    assert evaluate_routing_predicates(e_brief) == "veas-effects"

    c_brief = HandoffBrief(
        task_id="CROP-ROUTE",
        target_agent="veas-coordinator",
        goal="Analyze crop",
        deliverable="CropAnalysisResult",
        smart_crop=True,
    )
    assert evaluate_routing_predicates(c_brief) == "veas-crop-analyzer"

    # Handoff IO roundtrip
    combined = HandoffBrief(
        task_id="VEAS03-IO",
        target_agent="veas-coordinator",
        goal="Roundtrip",
        deliverable="Done",
        cinematic_transitions=True,
        cinematic_effects=True,
        smart_crop=True,
    )
    handoff_file = tmp_path / "VEAS03-IO.md"
    write_handoff(combined, handoff_file)
    loaded = read_handoff(handoff_file)
    assert loaded.cinematic_transitions is True
    assert loaded.cinematic_effects is True
    assert loaded.smart_crop is True

    # State machine forwarding
    machine = CoordinatorStateMachine(task_id="FWD-03", workspace_root=tmp_path)
    machine.handoff = machine.handoff.model_copy(
        update={"cinematic_transitions": True, "cinematic_effects": True, "smart_crop": True}
    )
    machine.transition_next_tier("veas-transitions")
    assert machine.handoff.cinematic_transitions is True
    assert machine.handoff.cinematic_effects is True
    assert machine.handoff.smart_crop is True


def test_route_veas04_flags_and_handoff_roundtrip(tmp_path):
    """VEAS-04: Zero-token routing for photo_integration, overlay_enabled, production_master."""
    p_brief = HandoffBrief(
        task_id="PHOTO-ROUTE",
        target_agent="veas-coordinator",
        goal="Animate photos",
        deliverable="PhotoPlan",
        photo_integration=True,
    )
    assert evaluate_routing_predicates(p_brief) == "veas-photo-animator"

    o_brief = HandoffBrief(
        task_id="OV-ROUTE",
        target_agent="veas-coordinator",
        goal="Apply overlays",
        deliverable="OverlayPlan",
        overlay_enabled=True,
    )
    assert evaluate_routing_predicates(o_brief) == "veas-overlay"

    m_brief = HandoffBrief(
        task_id="MASTER-ROUTE",
        target_agent="veas-coordinator",
        goal="Master output",
        deliverable="ProductionMasterPlan",
        production_master=True,
    )
    assert evaluate_routing_predicates(m_brief) == "veas-production-master"

    combined = HandoffBrief(
        task_id="VEAS04-IO",
        target_agent="veas-coordinator",
        goal="Roundtrip",
        deliverable="Done",
        photo_integration=True,
        overlay_enabled=True,
        production_master=True,
    )
    handoff_file = tmp_path / "VEAS04-IO.md"
    write_handoff(combined, handoff_file)
    loaded = read_handoff(handoff_file)
    assert loaded.photo_integration is True
    assert loaded.overlay_enabled is True
    assert loaded.production_master is True

    machine = CoordinatorStateMachine(task_id="FWD-04", workspace_root=tmp_path)
    machine.handoff = machine.handoff.model_copy(
        update={
            "photo_integration": True,
            "overlay_enabled": True,
            "production_master": True,
        }
    )
    machine.transition_next_tier("veas-photo-animator")
    assert machine.handoff.photo_integration is True
    assert machine.handoff.overlay_enabled is True
    assert machine.handoff.production_master is True


def test_route_transition_decide_before_cinematic_transitions(tmp_path):
    """VEAS-04 #2: transition_decide routes to veas-transition-decider before cinematic_transitions."""
    brief = HandoffBrief(
        task_id="T-DECIDE-ROUTE",
        target_agent="veas-coordinator",
        goal="Decide editorial cut boundaries",
        deliverable="TransitionPlan",
        transition_decide=True,
        cinematic_transitions=True,
    )
    assert evaluate_routing_predicates(brief) == "veas-transition-decider"

    handoff_file = tmp_path / "T-DECIDE-ROUTE.md"
    write_handoff(brief, handoff_file)
    loaded = read_handoff(handoff_file)
    assert loaded.transition_decide is True
    assert loaded.cinematic_transitions is True

    machine = CoordinatorStateMachine(task_id="FWD-DECIDE", workspace_root=tmp_path)
    machine.handoff = machine.handoff.model_copy(update={"transition_decide": True})
    machine.transition_next_tier("veas-transition-decider")
    assert machine.handoff.transition_decide is True


def test_handoff_io_and_coordinator_trend_flags(tmp_path):
    """VEAS-05 #14 & #15: learn_trends/apply_trends roundtrip & CoordinatorStateMachine propagation."""
    default_brief = HandoffBrief(
        task_id="TREND-DEF",
        target_agent="veas-coordinator",
        goal="Default",
        deliverable="Done",
    )
    assert default_brief.learn_trends is False
    assert default_brief.apply_trends is False

    trend_brief = HandoffBrief(
        task_id="TREND-IO",
        target_agent="veas-coordinator",
        goal="Apply and learn trends",
        deliverable="Done",
        learn_trends=True,
        apply_trends=True,
        slow_motion=True,
    )
    assert evaluate_routing_predicates(trend_brief) == "veas-slowmo-master"

    handoff_file = tmp_path / "TREND-IO.md"
    write_handoff(trend_brief, handoff_file)
    loaded = read_handoff(handoff_file)
    assert loaded.learn_trends is True
    assert loaded.apply_trends is True

    machine = CoordinatorStateMachine(task_id="FWD-TREND", workspace_root=tmp_path)
    machine.handoff = machine.handoff.model_copy(
        update={"learn_trends": True, "apply_trends": True}
    )
    machine.transition_next_tier("veas-director")
    assert machine.handoff.learn_trends is True
    assert machine.handoff.apply_trends is True


def test_veas06_coordinator_look01_reel_flag_propagation(tmp_path) -> None:
    """VEAS-06 #12: HandoffBrief.look01_reel propagates across transition_next_tier with extra=forbid."""
    sm = CoordinatorStateMachine(task_id="LOOK01-COORD", workspace_root=tmp_path)
    sm.handoff = sm.handoff.model_copy(update={"look01_reel": True, "color_grade": True})
    sm.transition_next_tier(target_agent="veas-colorist", goal="Grade Look 01")
    assert sm.handoff.look01_reel is True
    assert evaluate_routing_predicates(sm.handoff) == "veas-colorist"


def test_veas07_handoff_audio_query_roundtrip_and_propagation(tmp_path) -> None:
    """VEAS-07 #12: HandoffBrief.audio_query roundtrips and propagates across transition_next_tier."""
    brief = HandoffBrief(
        task_id="AUDIO-Q",
        target_agent="veas-coordinator",
        goal="Discover trending audio",
        deliverable="AudioAcquisitionResult",
        audio_query="phonk drift beat",
    )
    handoff_file = tmp_path / "AUDIO-Q.md"
    write_handoff(brief, handoff_file)
    loaded = read_handoff(handoff_file)
    assert loaded.audio_query == "phonk drift beat"

    sm = CoordinatorStateMachine(task_id="AUDIO-FWD", workspace_root=tmp_path)
    sm.handoff = sm.handoff.model_copy(update={"audio_query": "synthwave drive"})
    sm.transition_next_tier(target_agent="veas-storyteller", goal="Build storyline")
    assert sm.handoff.audio_query == "synthwave drive"
