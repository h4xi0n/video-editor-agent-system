"""Pydantic v2 domain schemas and JSON Schema export facilities."""

import json
from pathlib import Path
from typing import List, Optional

from veas.models.creative import (
    AcrossfadeCurve,
    AnamorphicFlareCue,
    AudioProfile,
    BeatGridSegmentSpec,
    BeatGridTransitionSpec,
    ClipColorMetrics,
    ClipProfile,
    ColorGradeProfile,
    CreativeStyleProfile,
    CreativeTrendProfile,
    CropAnalysisResult,
    CropKeyframe,
    CropWindow,
    DominantPalette,
    EffectDirective,
    EffectPreset,
    EffectPresetName,
    EffectsPlan,
    FontCatalogEntry,
    FontClass,
    FontLicenseTier,
    LumaCategory,
    LutCatalogEntry,
    LutCategory,
    LutLicenseTier,
    MasteringPreset,
    MasteringPresetName,
    MoodyGradeSpec,
    MotionProfile,
    MusicStructure,
    MusicZone,
    OverlayBlendMode,
    OverlayDirective,
    OverlayPlan,
    OverlayPosition,
    OverlayType,
    PacingMap,
    PacingSegment,
    PhotoFramingMode,
    PhotoMotionPreset,
    PhotoMotionPresetName,
    PhotoPlan,
    PhotoSegmentDirective,
    ProductionAuditCheck,
    ProductionMasterPlan,
    ReferenceAnalysis,
    ScriptCode,
    ShotBoundary,
    SlowMotionCandidate,
    SlowMotionPlan,
    SpeedRampSegment,
    StoryBeat,
    StorylinePlan,
    StyleArchetype,
    StyleFeatureVector,
    StyleObservation,
    SubtitleStyleProfile,
    TextStyleProfile,
    TransitionDirective,
    TransitionPlan,
    TransitionPreset,
    TransitionPresetName,
    TrendDelta,
)
from veas.models.edl import (
    AudioBed,
    ColorGradeSpec,
    ExecutionMode,
    SubtitleSpec,
    TimelineEDL,
    VideoSegment,
)
from veas.models.handoff import (
    ExecutionModeFlag,
    HandoffBrief,
    ModelClass,
    SpawnStatus,
)
from veas.models.manifest import (
    HardwareInfo,
    RenderManifest,
    SourceAssetChecksum,
)
from veas.models.probe import (
    AudioStreamInfo,
    MediaProbeManifest,
    VideoStreamInfo,
)
from veas.models.qc import (
    AuditStatus,
    AuditType,
    AVSyncMetrics,
    ColorGamutMetrics,
    LoudnessMetrics,
    QCAuditReport,
    RenderMetrics,
)
from veas.models.treatment import (
    CreativeTreatment,
    NarrativeSection,
    PacingDirective,
)

__all__ = [
    # Probe
    "VideoStreamInfo",
    "AudioStreamInfo",
    "MediaProbeManifest",
    # Treatment
    "PacingDirective",
    "NarrativeSection",
    "CreativeTreatment",
    # EDL
    "ExecutionMode",
    "VideoSegment",
    "AudioBed",
    "ColorGradeSpec",
    "SubtitleSpec",
    "TimelineEDL",
    # QC
    "AuditStatus",
    "AuditType",
    "AVSyncMetrics",
    "ColorGamutMetrics",
    "LoudnessMetrics",
    "RenderMetrics",
    "QCAuditReport",
    # Manifest
    "SourceAssetChecksum",
    "HardwareInfo",
    "RenderManifest",
    # Handoff
    "ExecutionModeFlag",
    "SpawnStatus",
    "ModelClass",
    "HandoffBrief",
    # Creative
    "DominantPalette",
    "AudioProfile",
    "MotionProfile",
    "ShotBoundary",
    "ReferenceAnalysis",
    "PacingSegment",
    "PacingMap",
    "ColorGradeProfile",
    "SubtitleStyleProfile",
    "CreativeStyleProfile",
    "SlowMotionCandidate",
    "SpeedRampSegment",
    "SlowMotionPlan",
    "ClipProfile",
    "MusicZone",
    "MusicStructure",
    "StoryBeat",
    "StorylinePlan",
    "TransitionPresetName",
    "AcrossfadeCurve",
    "EffectPresetName",
    "TransitionPreset",
    "TransitionDirective",
    "TransitionPlan",
    "EffectPreset",
    "EffectDirective",
    "EffectsPlan",
    "FontLicenseTier",
    "ScriptCode",
    "FontClass",
    "FontCatalogEntry",
    "LutLicenseTier",
    "LutCategory",
    "LutCatalogEntry",
    "TextStyleProfile",
    "CropWindow",
    "CropKeyframe",
    "CropAnalysisResult",
    "PhotoMotionPresetName",
    "PhotoFramingMode",
    "PhotoMotionPreset",
    "PhotoSegmentDirective",
    "PhotoPlan",
    "OverlayType",
    "OverlayPosition",
    "OverlayBlendMode",
    "OverlayDirective",
    "OverlayPlan",
    "MasteringPresetName",
    "MasteringPreset",
    "ProductionAuditCheck",
    "ProductionMasterPlan",
    "StyleFeatureVector",
    "StyleObservation",
    "TrendDelta",
    "StyleArchetype",
    "CreativeTrendProfile",
    "LumaCategory",
    "ClipColorMetrics",
    "MoodyGradeSpec",
    "AnamorphicFlareCue",
    "BeatGridSegmentSpec",
    "BeatGridTransitionSpec",
    # Helper
    "export_schemas",
]


def export_schemas(output_dir: Optional[Path] = None) -> List[Path]:
    """Export JSON Schema draft-07 definitions for core VEAS domain models."""
    target_dir = output_dir or Path(".veas/schemas")
    target_dir.mkdir(parents=True, exist_ok=True)

    models_to_export = {
        "MediaProbeManifest": MediaProbeManifest,
        "CreativeTreatment": CreativeTreatment,
        "TimelineEDL": TimelineEDL,
        "QCAuditReport": QCAuditReport,
        "RenderManifest": RenderManifest,
        "HandoffBrief": HandoffBrief,
        "ReferenceAnalysis": ReferenceAnalysis,
        "CreativeStyleProfile": CreativeStyleProfile,
        "SlowMotionPlan": SlowMotionPlan,
        "StorylinePlan": StorylinePlan,
        "TransitionPlan": TransitionPlan,
        "EffectsPlan": EffectsPlan,
        "CropAnalysisResult": CropAnalysisResult,
        "PhotoPlan": PhotoPlan,
        "OverlayPlan": OverlayPlan,
        "ProductionMasterPlan": ProductionMasterPlan,
        "CreativeTrendProfile": CreativeTrendProfile,
    }

    generated_paths = []
    for name, model_cls in models_to_export.items():
        schema_file = target_dir / f"{name}.schema.json"
        schema_data = model_cls.model_json_schema()
        schema_file.write_text(json.dumps(schema_data, indent=2), encoding="utf-8")
        generated_paths.append(schema_file)

    return generated_paths
