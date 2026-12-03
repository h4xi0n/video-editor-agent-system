"""Unit tests for CREA-01 Pydantic v2 creative intelligence models (100% coverage target)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from veas.models import export_schemas
from veas.models.creative import (
    AudioProfile,
    ColorGradeProfile,
    CreativeStyleProfile,
    DominantPalette,
    MotionProfile,
    PacingMap,
    ReferenceAnalysis,
    ShotBoundary,
    SubtitleStyleProfile,
)

pytestmark = pytest.mark.unit


class TestDominantPalette:
    def test_valid_creation(self, fixture_dominant_palette):
        p = fixture_dominant_palette
        assert len(p.hex_colors) == 5
        assert p.saturation_mean == pytest.approx(0.72)
        assert p.brightness_mean == pytest.approx(0.58)

    def test_frozen_enforcement(self, fixture_dominant_palette):
        with pytest.raises((ValidationError, TypeError)):
            fixture_dominant_palette.saturation_mean = 0.99

    def test_extra_field_rejection(self):
        with pytest.raises(ValidationError):
            DominantPalette(
                hex_colors=["#FF6B35"],
                lab_centroids=[[55.0, 38.0, 42.0]],
                saturation_mean=0.5,
                brightness_mean=0.5,
                unknown_field="oops",
            )

    def test_hex_color_format_validation(self):
        with pytest.raises(ValidationError):
            DominantPalette(
                hex_colors=["NOTAHEX"],
                lab_centroids=[[55.0, 38.0, 42.0]],
                saturation_mean=0.5,
                brightness_mean=0.5,
            )

    @pytest.mark.parametrize("sat", [-0.1, 1.1])
    def test_saturation_range(self, sat):
        with pytest.raises(ValidationError):
            DominantPalette(
                hex_colors=["#FF6B35"],
                lab_centroids=[[55.0, 38.0, 42.0]],
                saturation_mean=sat,
                brightness_mean=0.5,
            )


class TestAudioProfile:
    def test_valid_energetic(self, fixture_audio_profile_energetic):
        p = fixture_audio_profile_energetic
        assert p.bpm == pytest.approx(128.0)
        assert p.tempo_stability == pytest.approx(0.05)

    def test_bpm_range_too_low(self):
        with pytest.raises(ValidationError) as exc:
            AudioProfile(
                bpm=0.0,
                beat_times=[],
                spectral_centroid_mean=1000.0,
                zcr_mean=0.05,
                energy_envelope=[],
                tempo_stability=0.5,
            )
        assert "bpm" in str(exc.value).lower()

    def test_bpm_range_too_high(self):
        with pytest.raises(ValidationError):
            AudioProfile(
                bpm=401.0,
                beat_times=[],
                spectral_centroid_mean=1000.0,
                zcr_mean=0.05,
                energy_envelope=[],
                tempo_stability=0.5,
            )

    def test_bpm_boundary_valid(self):
        p = AudioProfile(
            bpm=400.0,
            beat_times=[],
            spectral_centroid_mean=1000.0,
            zcr_mean=0.05,
            energy_envelope=[],
            tempo_stability=0.5,
        )
        assert p.bpm == pytest.approx(400.0)

    def test_beat_times_unsorted(self):
        with pytest.raises(ValidationError) as exc:
            AudioProfile(
                bpm=120.0,
                beat_times=[2.0, 1.0, 3.0],
                spectral_centroid_mean=1000.0,
                zcr_mean=0.05,
                energy_envelope=[],
                tempo_stability=0.5,
            )
        assert "sorted" in str(exc.value).lower()


class TestMotionProfile:
    @pytest.mark.parametrize("cls", ["static", "gentle", "dynamic", "frantic"])
    def test_valid_motion_class_literals(self, cls):
        m = MotionProfile(mean_magnitude=10.0, peak_magnitude=20.0, motion_class=cls)
        assert m.motion_class == cls

    def test_invalid_motion_class_literal(self):
        with pytest.raises(ValidationError):
            MotionProfile(mean_magnitude=10.0, peak_magnitude=20.0, motion_class="extreme")

    def test_peak_must_be_gte_mean(self):
        with pytest.raises(ValidationError):
            MotionProfile(mean_magnitude=25.0, peak_magnitude=10.0, motion_class="dynamic")


class TestShotBoundary:
    def test_duration_consistency(self, fixture_dominant_palette):
        sb = ShotBoundary(
            start_sec=0.0,
            end_sec=4.0,
            duration_sec=4.0,
            dominant_palette=fixture_dominant_palette,
        )
        assert sb.duration_sec == pytest.approx(4.0)

    def test_duration_mismatch_rejected(self, fixture_dominant_palette):
        with pytest.raises(ValidationError):
            ShotBoundary(
                start_sec=0.0,
                end_sec=4.0,
                duration_sec=3.5,
                dominant_palette=fixture_dominant_palette,
            )

    def test_start_must_precede_end(self, fixture_dominant_palette):
        with pytest.raises(ValidationError):
            ShotBoundary(
                start_sec=5.0,
                end_sec=2.0,
                duration_sec=3.0,
                dominant_palette=fixture_dominant_palette,
            )


class TestReferenceAnalysis:
    def test_valid_creation(self, fixture_reference_analysis):
        ra = fixture_reference_analysis
        assert ra.duration_sec == pytest.approx(60.0)
        assert len(ra.shot_boundaries) == 3
        assert ra.cut_rhythm_class == "fast"

    @pytest.mark.parametrize("cls", ["slow", "moderate", "fast", "music-video"])
    def test_cut_rhythm_class_literals(self, cls, fixture_reference_analysis):
        ra = fixture_reference_analysis.model_copy(update={"cut_rhythm_class": cls})
        assert ra.cut_rhythm_class == cls

    def test_invalid_cut_rhythm_class(self, fixture_reference_analysis):
        with pytest.raises(ValidationError):
            ReferenceAnalysis.model_validate(
                {**fixture_reference_analysis.model_dump(), "cut_rhythm_class": "hyperspeed"}
            )


class TestPacingMap:
    def test_segments_non_empty(self):
        with pytest.raises(ValidationError):
            PacingMap(segments=[], total_duration_sec=10.0, beat_aligned=True, bpm=120.0)

    def test_total_duration_positive(self, fixture_pacing_map):
        with pytest.raises(ValidationError):
            PacingMap(
                segments=fixture_pacing_map.segments,
                total_duration_sec=0.0,
                beat_aligned=True,
                bpm=120.0,
            )

    def test_valid_pacing_map(self, fixture_pacing_map):
        assert len(fixture_pacing_map.segments) == 3
        assert fixture_pacing_map.segments[0].duration_sec == pytest.approx(20.0)


class TestColorGradeProfile:
    VALID_MOODS = [
        "golden-hour",
        "neon-noir",
        "desaturated-drama",
        "vibrant-pop",
        "cool-tech",
        "warm-analog",
        "cool-blue",
        "neutral",
    ]

    @pytest.mark.parametrize("mood", VALID_MOODS)
    def test_all_8_moods_valid(self, mood):
        p = ColorGradeProfile(
            mood=mood,
            shadows_rgb=(0.0, 0.0, 0.0),
            midtones_rgb=(1.0, 1.0, 1.0),
            highlights_rgb=(1.0, 1.0, 1.0),
            saturation_scale=1.0,
            contrast_scale=1.0,
            lut_name="test.cube",
        )
        assert p.mood == mood

    def test_invalid_mood_rejection(self):
        with pytest.raises(ValidationError):
            ColorGradeProfile(
                mood="psychedelic",
                shadows_rgb=(0.0, 0.0, 0.0),
                midtones_rgb=(1.0, 1.0, 1.0),
                highlights_rgb=(1.0, 1.0, 1.0),
                saturation_scale=1.0,
                contrast_scale=1.0,
                lut_name="test.cube",
            )


class TestSubtitleStyleProfile:
    def test_invalid_hex_color(self):
        with pytest.raises(ValidationError):
            SubtitleStyleProfile(
                animation="fade",
                font_size_scale=1.0,
                color_hex="WHITE",
                outline_weight=1.0,
                timing_lead_frames=0,
            )


class TestCreativeStyleProfile:
    def test_full_composition(self, fixture_creative_style_profile):
        p = fixture_creative_style_profile
        assert p.color_grade.mood == "vibrant-pop"
        assert p.subtitle_style.animation == "kinetic-bounce"

    def test_json_roundtrip(self, fixture_creative_style_profile):
        raw = fixture_creative_style_profile.model_dump_json()
        reloaded = CreativeStyleProfile.model_validate(json.loads(raw))
        assert reloaded.color_grade.mood == fixture_creative_style_profile.color_grade.mood
        assert reloaded.pacing_map.bpm == pytest.approx(
            fixture_creative_style_profile.pacing_map.bpm
        )

    def test_export_schemas_includes_creative_models(self, tmp_path):
        paths = export_schemas(output_dir=tmp_path)
        names = {p.name for p in paths}
        assert "ReferenceAnalysis.schema.json" in names
        assert "CreativeStyleProfile.schema.json" in names


def test_veas03_transition_sfx_and_flare_models():
    """VEAS-03 #1 & Edge #8: TransitionSfxSpec, FlareSpec, TransitionDirective backward compat, and TransitionAudioQCMetrics."""
    from veas.models.creative import FlareSpec, TransitionDirective, TransitionSfxSpec
    from veas.models.qc import AuditType, TransitionAudioQCMetrics

    d_default = TransitionDirective(
        from_segment_id="seg_00",
        to_segment_id="seg_01",
        duration_sec=0.5,
        offset_sec=1.5,
    )
    assert d_default.sfx is None
    assert d_default.flare is None

    sfx = TransitionSfxSpec(
        preset="whoosh_whip", peak_offset_sec=0.15, gain_db=-4.5, duration_sec=0.35
    )
    flare = FlareSpec(mode="procedural", intensity=0.7, warmth=0.4)
    d_flare = TransitionDirective(
        from_segment_id="seg_00",
        to_segment_id="seg_01",
        preset="flare_leak",
        duration_sec=0.55,
        offset_sec=1.45,
        sfx=sfx,
        flare=flare,
    )
    assert d_flare.sfx == sfx
    assert d_flare.flare == flare

    with pytest.raises(ValidationError):
        sfx.gain_db = 0.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        TransitionSfxSpec(preset="invalid_sfx")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        TransitionSfxSpec(gain_db=20.0)
    with pytest.raises(ValidationError):
        FlareSpec(intensity=1.5)
    with pytest.raises(ValidationError):
        TransitionSfxSpec(preset="whoosh_soft", unknown_field=1)  # type: ignore[call-arg]

    qc_metrics = TransitionAudioQCMetrics(
        transitions_checked=2,
        max_sync_error_ms=12.5,
        collisions_count=0,
        true_peak_dbtp=-1.8,
    )
    assert AuditType.TRANSITION_AUDIO.value == "transition_audio"
    assert qc_metrics.sync_tolerance_ms == 40.0
    assert qc_metrics.true_peak_max_dbtp == -1.0
    with pytest.raises(ValidationError):
        qc_metrics.collisions_count = 1  # type: ignore[misc]


def test_veas04_transition_directive_and_boundary_signals():
    """VEAS-04 #1: TransitionDirective edit_type invariants, TransitionPlan counts, and BoundarySignals."""
    from veas.models.creative import BoundarySignals, TransitionDirective, TransitionPlan

    hc = TransitionDirective(
        from_segment_id="s0",
        to_segment_id="s1",
        edit_type="hard_cut",
        duration_sec=0.0,
        offset_sec=3.0,
    )
    assert hc.edit_type == "hard_cut"

    jc = TransitionDirective(
        from_segment_id="s1",
        to_segment_id="s2",
        edit_type="j_cut",
        duration_sec=0.0,
        offset_sec=6.0,
        audio_lead_sec=0.8,
    )
    lc = TransitionDirective(
        from_segment_id="s2",
        to_segment_id="s3",
        edit_type="l_cut",
        duration_sec=0.0,
        offset_sec=9.0,
        audio_linger_sec=0.7,
    )
    tr = TransitionDirective(
        from_segment_id="s3",
        to_segment_id="s4",
        edit_type="transition",
        backend="ffmpeg_custom",
        preset="luma_fade",
        duration_sec=0.5,
        offset_sec=11.5,
    )

    plan = TransitionPlan(
        task_id="VEAS-04",
        enabled=True,
        editorial_mode="auto",
        directives=[hc, jc, lc, tr],
        total_overlap_sec=0.5,
        effective_duration_sec=14.5,
    )
    assert plan.hard_cut_count == 1
    assert plan.split_edit_count == 2
    assert plan.transition_count == 1

    # Invalid combinations rejected by @model_validator
    with pytest.raises(ValidationError):
        TransitionDirective(
            from_segment_id="s0",
            to_segment_id="s1",
            edit_type="hard_cut",
            duration_sec=0.5,
            offset_sec=3.0,
        )
    with pytest.raises(ValidationError):
        TransitionDirective(
            from_segment_id="s0",
            to_segment_id="s1",
            edit_type="transition",
            duration_sec=0.0,
            offset_sec=3.0,
        )
    with pytest.raises(ValidationError):
        TransitionDirective(
            from_segment_id="s0",
            to_segment_id="s1",
            edit_type="j_cut",
            duration_sec=0.0,
            offset_sec=3.0,
            audio_lead_sec=0.0,
        )
    with pytest.raises(ValidationError):
        TransitionDirective(
            from_segment_id="s0",
            to_segment_id="s1",
            edit_type="l_cut",
            duration_sec=0.0,
            offset_sec=3.0,
            audio_linger_sec=0.0,
        )

    sig = BoundarySignals(act_boundary=True, scene_delta=0.8, beat_strength=0.9)
    with pytest.raises(ValidationError):
        sig.act_boundary = False  # type: ignore[misc]
    with pytest.raises(ValidationError):
        BoundarySignals(unknown_field=1)  # type: ignore[call-arg]


class TestStyleFeatureVectorAndTrendModels:
    """VEAS-05 #1 & #2: StyleFeatureVector, StyleObservation, TrendDelta, StyleArchetype, CreativeTrendProfile."""

    def test_style_feature_vector_bounds_frozen_and_normalized_array(self):
        import numpy as np

        from veas.models.creative import StyleFeatureVector

        vec = StyleFeatureVector(
            avg_shot_duration_sec=2.5,
            bpm=120.0,
            spectral_centroid_mean=2000.0,
            motion_mean=5.0,
            saturation_mean=0.6,
            brightness_mean=0.5,
            lab_mean_a=10.0,
            lab_mean_b=-10.0,
            contrast_scale=1.1,
            cut_rhythm_class="fast",
            motion_class="gentle",
            mood="vibrant-pop",
        )
        arr = vec.to_normalized_array()
        assert arr.shape == (10,)
        assert arr.dtype == np.float64
        assert np.all((arr >= 0.0) & (arr <= 1.0))

        extreme = StyleFeatureVector(
            avg_shot_duration_sec=500.0,
            bpm=400.0,
            spectral_centroid_mean=50000.0,
            motion_mean=200.0,
            saturation_mean=1.0,
            brightness_mean=0.0,
            lab_mean_a=500.0,
            lab_mean_b=-500.0,
            contrast_scale=10.0,
            cut_rhythm_class="slow",
            motion_class="frantic",
            mood="neutral",
        )
        ext_arr = extreme.to_normalized_array()
        assert np.all((ext_arr >= 0.0) & (ext_arr <= 1.0))

        with pytest.raises(ValidationError):
            vec.bpm = 130.0  # type: ignore[misc]
        with pytest.raises(ValidationError):
            StyleFeatureVector(
                avg_shot_duration_sec=0.0,
                bpm=120.0,
                spectral_centroid_mean=2000.0,
                motion_mean=5.0,
                saturation_mean=0.5,
                brightness_mean=0.5,
                lab_mean_a=0.0,
                lab_mean_b=0.0,
                cut_rhythm_class="fast",
                motion_class="gentle",
                mood="neutral",
                extra_field=1,  # type: ignore[call-arg]
            )

    @pytest.mark.parametrize(
        "field,bad_val",
        [
            ("feedback_score", -1.1),
            ("feedback_score", 1.1),
            ("weight", -0.1),
            ("weight", 2.1),
        ],
    )
    def test_style_observation_bounds(self, field, bad_val):
        from datetime import datetime, timezone

        from veas.models.creative import StyleFeatureVector, StyleObservation

        fv = StyleFeatureVector(
            avg_shot_duration_sec=2.0,
            bpm=120.0,
            spectral_centroid_mean=2000.0,
            motion_mean=4.0,
            saturation_mean=0.5,
            brightness_mean=0.5,
            lab_mean_a=0.0,
            lab_mean_b=0.0,
            cut_rhythm_class="fast",
            motion_class="gentle",
            mood="neutral",
        )
        kwargs = {
            "observation_id": "obs-1",
            "idempotency_key": "reference::clip.mp4",
            "timestamp": datetime.now(timezone.utc),
            "source_type": "reference",
            "source_label": "clip.mp4",
            "features": fv,
            "weight": 1.0,
            field: bad_val,
        }
        with pytest.raises(ValidationError):
            StyleObservation(**kwargs)

    def test_trend_models_roundtrip_and_export_schemas(self, tmp_path):
        from datetime import datetime, timezone

        from veas.models.creative import (
            CreativeTrendProfile,
            StyleArchetype,
            StyleFeatureVector,
            StyleObservation,
            TrendDelta,
        )

        fv = StyleFeatureVector(
            avg_shot_duration_sec=2.0,
            bpm=120.0,
            spectral_centroid_mean=2000.0,
            motion_mean=4.0,
            saturation_mean=0.5,
            brightness_mean=0.5,
            lab_mean_a=0.0,
            lab_mean_b=0.0,
            cut_rhythm_class="fast",
            motion_class="gentle",
            mood="neutral",
        )
        cg = ColorGradeProfile(
            mood="neutral",
            shadows_rgb=(0.0, 0.0, 0.0),
            midtones_rgb=(1.0, 1.0, 1.0),
            highlights_rgb=(1.0, 1.0, 1.0),
            saturation_scale=1.0,
            contrast_scale=1.0,
            lut_name="neutral.cube",
        )
        sub = SubtitleStyleProfile(
            animation="fade",
            font_size_scale=1.0,
            color_hex="#FFFFFF",
            outline_weight=1.5,
            timing_lead_frames=1,
        )
        obs = StyleObservation(
            observation_id="obs-1",
            idempotency_key="reference::clip.mp4",
            timestamp=datetime.now(timezone.utc),
            source_type="reference",
            source_label="clip.mp4",
            features=fv,
            color_grade=cg,
            subtitle_style=sub,
            weight=1.0,
            tags=["tech"],
        )
        assert StyleObservation.model_validate_json(obs.model_dump_json()) == obs

        delta = TrendDelta(
            window_size=5,
            avg_shot_duration_delta_sec=-0.2,
            bpm_delta=4.0,
            saturation_delta=0.05,
            brightness_delta=0.01,
            motion_delta=0.5,
            summary="W=5: shot -0.20s",
        )
        arch = StyleArchetype(
            archetype_id="default",
            label="Default",
            sample_count=1,
            centroid_features=fv,
            color_grade=cg,
            subtitle_style=sub,
            confidence=0.5,
        )
        profile = CreativeTrendProfile(
            updated_at=datetime.now(timezone.utc),
            total_observations=1,
            positive_observations=1,
            global_centroid=fv,
            recommended_color_grade=cg,
            recommended_subtitle_style=sub,
            trend_delta=delta,
            archetypes=[arch],
            tag_centroids={"tech": fv},
        )
        assert CreativeTrendProfile.model_validate_json(profile.model_dump_json()) == profile

        schemas = export_schemas(tmp_path)
        assert (tmp_path / "CreativeTrendProfile.schema.json") in schemas
        data = json.loads(
            (tmp_path / "CreativeTrendProfile.schema.json").read_text(encoding="utf-8")
        )
        assert data["title"] == "CreativeTrendProfile"


@pytest.mark.unit
class TestFontAndTextStyleModels:
    """VEAS-05 #13: Pydantic v2 validation for font catalog, text style, and subtitle models."""

    def test_text_style_profile_validation_and_extra_forbid(self) -> None:
        from pydantic import ValidationError

        from veas.models.creative import FontCatalogEntry, FontLicenseTier, TextStyleProfile

        profile = TextStyleProfile(fill_hex="#FFAA00", pill_hex="#112233")
        assert profile.fill_hex == "#FFAA00"

        with pytest.raises(ValidationError):
            TextStyleProfile(fill_hex="not-a-hex")

        with pytest.raises(ValidationError):
            TextStyleProfile(relative_position=(1.5, 0.5))

        with pytest.raises(ValidationError):
            FontCatalogEntry(
                family="Test",
                scripts=["ml"],
                license="OFL-1.1",
                license_tier=FontLicenseTier.OSS,
                filename="test.ttf",
                unknown_field="x",  # type: ignore[call-arg]
            )

    def test_subtitle_spec_fonts_dir_backward_compat(self) -> None:
        from veas.models.edl import SubtitleSpec

        sub_default = SubtitleSpec(transcript_path=Path("a.srt"))
        assert sub_default.fonts_dir is None

        sub_with_dir = SubtitleSpec(
            transcript_path=Path("a.srt"),
            fonts_dir=Path(".veas/fonts"),
        )
        assert sub_with_dir.fonts_dir == Path(".veas/fonts")

    def test_lut_catalog_entry_and_exports(self) -> None:
        """VEAS-06 #2: LutLicenseTier, LutCategory, LutCatalogEntry validation & exports."""
        from pydantic import ValidationError

        from veas.models import LutCatalogEntry, LutCategory, LutLicenseTier

        oss_entry = LutCatalogEntry(
            name="Kodak Portra 400",
            category="film_stock",
            license="MIT",
            license_tier=LutLicenseTier.OSS,
            filename="kodak_portra_400.cube",
            lut_size=33,
        )
        assert oss_entry.license_tier == LutLicenseTier.OSS
        assert oss_entry.lut_size == 33

        personal_entry = LutCatalogEntry(
            name="Juan Melara 2383",
            category="personal",
            license="PERSONAL_USE_ONLY",
            license_tier=LutLicenseTier.PERSONAL_USE_ONLY,
            filename="jm_2383.cube",
        )
        assert personal_entry.license_tier == LutLicenseTier.PERSONAL_USE_ONLY
        assert LutCategory is not None

        with pytest.raises(ValidationError):
            oss_entry.name = "mutated"  # type: ignore[misc]

        with pytest.raises(ValidationError):
            LutCatalogEntry(
                name="Bad",
                license="MIT",
                filename="bad.cube",
                unknown_field="x",  # type: ignore[call-arg]
            )


# ---------------------------------------------------------------------------
# VEAS-06 #1: Look 01 Models (ColorGradeSpec, MasteringPreset, Look01EditPlan)
# ---------------------------------------------------------------------------


def test_veas06_look01_models_roundtrip_and_validation() -> None:
    from pydantic import ValidationError

    from veas.models.creative import Look01EditPlan, Look01SegmentSpec, MasteringPreset
    from veas.models.edl import ColorGradeSpec

    cg = ColorGradeSpec(
        lut_path=Path("Look01.cube"),
        lut_interp="tetrahedral",
        lut_bit_depth="rgb48le",
        input_color_range="tv",
        input_color_matrix="bt709",
        vignette_angle="PI/8",
        grain_c0s=4,
        source_log_profile="slog3",
    )
    assert cg.uses_look01_chain is True
    cg_reloaded = ColorGradeSpec.model_validate_json(cg.model_dump_json())
    assert cg_reloaded == cg

    with pytest.raises(ValidationError):
        ColorGradeSpec(unknown_field="x")  # type: ignore[call-arg]

    seg = Look01SegmentSpec(
        segment_id="s1",
        source_clip="clip1.mp4",
        in_point_sec=0.0,
        out_point_sec=2.5,
        speed_curve=[1.0, 0.25, 1.0],
        transition="strip_transition",
        effects=["bw_band"],
        sfx_cue="whoosh_soft",
    )
    plan = Look01EditPlan(project_name="ktm_reel", version=1, segments=[seg])
    assert Look01EditPlan.model_validate_json(plan.model_dump_json()) == plan

    with pytest.raises(ValidationError):
        Look01SegmentSpec(
            segment_id="bad",
            source_clip="clip1.mp4",
            in_point_sec=2.0,
            out_point_sec=1.0,
        )

    mp = MasteringPreset(
        name="social_reel_punchy",
        container=".mp4",
        video_codec="libx264",
        pixel_format="yuv420p",
        crf=18,
        maxrate_bps=8_000_000,
        bufsize_bps=16_000_000,
        target_fps=30.0,
        audio_codec="aac",
        target_width=1080,
        target_height=1920,
        target_lufs=-8.0,
        min_bitrate_bps=4_000_000,
    )
    assert mp.maxrate_bps == 8_000_000
