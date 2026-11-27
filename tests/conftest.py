"""Pytest fixtures and mock factories for the VEAS test suite."""

from pathlib import Path

import numpy as np
import pytest

from veas.models.edl import (
    AudioBed,
    ColorGradeSpec,
    ExecutionMode,
    SubtitleSpec,
    TimelineEDL,
    VideoSegment,
)
from veas.models.probe import (
    AudioStreamInfo,
    MediaProbeManifest,
    VideoStreamInfo,
)
from veas.models.treatment import (
    CreativeTreatment,
    NarrativeSection,
    PacingDirective,
)


@pytest.fixture
def sample_video_stream():
    return VideoStreamInfo(
        index=0,
        codec_name="h264",
        codec_long_name="H.264 / AVC / MPEG-4 AVC",
        profile="High",
        width=1920,
        height=1080,
        aspect_ratio="16:9",
        pixel_format="yuv420p",
        frame_rate="60/1",
        duration_sec=60.0,
        bit_rate=8000000,
    )


@pytest.fixture
def sample_audio_stream():
    return AudioStreamInfo(
        index=1,
        codec_name="aac",
        codec_long_name="AAC (Advanced Audio Coding)",
        sample_rate=48000,
        channels=2,
        channel_layout="stereo",
        duration_sec=60.0,
        bit_rate=320000,
    )


@pytest.fixture
def sample_probe_manifest(sample_video_stream, sample_audio_stream):
    return MediaProbeManifest(
        file_path=Path("assets/camera_take.mp4"),
        file_size_bytes=60000000,
        container_format="mov,mp4",
        duration_sec=60.0,
        overall_bit_rate=8320000,
        video_streams=[sample_video_stream],
        audio_streams=[sample_audio_stream],
    )


@pytest.fixture
def sample_treatment():
    return CreativeTreatment(
        task_id="VEAS-01",
        title="Agent Architecture Tutorial",
        target_duration_sec=45.0,
        target_aspect_ratio="16:9",
        emotional_arc="Inspiring and technical",
        pacing=PacingDirective(
            tempo="fast",
            max_pause_duration_sec=0.8,
            target_cut_frequency_sec=4.0,
        ),
        sections=[
            NarrativeSection(
                section_id="sec_01",
                title="Hook",
                narrative_purpose="Hook the developer audience",
                target_duration_sec=8.0,
                source_asset_id="take_01",
                target_in_sec=1.5,
                target_out_sec=9.5,
            )
        ],
    )


@pytest.fixture
def sample_edl():
    return TimelineEDL(
        task_id="VEAS-01",
        target_width=1920,
        target_height=1080,
        target_fps=60.0,
        audio_sample_rate=48000,
        segments=[
            VideoSegment(
                segment_id="seg_01",
                source_path=Path("assets/take_01.mp4"),
                in_point_sec=1.5,
                out_point_sec=9.5,
                speed_factor=1.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            ),
            VideoSegment(
                segment_id="seg_02",
                source_path=Path("assets/take_02.mp4"),
                in_point_sec=0.5,
                out_point_sec=12.0,
                speed_factor=1.0,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
            ),
        ],
        audio_bed=AudioBed(
            source_path=Path("assets/music.mp3"),
            base_volume_db=-18.0,
            ducking_enabled=True,
            ducking_attenuation_db=-14.0,
        ),
        color_grade=ColorGradeSpec(
            lut_path=Path("assets/filmic.cube"),
            contrast=1.1,
            brightness=0.02,
            saturation=1.05,
        ),
        subtitles=SubtitleSpec(
            transcript_path=Path("assets/transcript.json"),
            burn_in=True,
            font_size=24,
        ),
    )


@pytest.fixture
def synthetic_audio_pair():
    """Generate synthetic reference and target audio waveforms with +1.500s lag."""
    sr = 16000
    duration = 5.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)

    # Reference signal: 440 Hz tone burst at t = 0.5s to 1.5s
    ref = np.zeros_like(t, dtype=np.float32)
    burst_mask_ref = (t >= 0.5) & (t <= 1.5)
    ref[burst_mask_ref] = np.sin(2 * np.pi * 440 * t[burst_mask_ref])

    # Target signal: 440 Hz tone burst delayed by +1.500s (so at t = 2.0s to 3.0s)
    tgt = np.zeros_like(t, dtype=np.float32)
    burst_mask_tgt = (t >= 2.0) & (t <= 3.0)
    tgt[burst_mask_tgt] = np.sin(2 * np.pi * 440 * (t[burst_mask_tgt] - 1.5))

    return ref, tgt, sr


# ---------------------------------------------------------------------------
# CREA-01: Synthetic creative intelligence fixtures
# ---------------------------------------------------------------------------

FIXTURE_BEAT_TIMES_120BPM = [i * 0.5 for i in range(120)]
FIXTURE_BEAT_TIMES_128BPM = [round(i * (60.0 / 128), 4) for i in range(128)]
FIXTURE_BEAT_TIMES_70BPM = [round(i * (60.0 / 70), 4) for i in range(70)]


@pytest.fixture
def fixture_dominant_palette():
    from veas.models.creative import DominantPalette

    return DominantPalette(
        hex_colors=["#FF6B35", "#004E89", "#1A936F", "#C6D8AF", "#F18F01"],
        lab_centroids=[
            [55.0, 38.0, 42.0],
            [19.0, 10.0, -42.0],
            [55.0, -34.0, 20.0],
            [83.0, -11.0, 11.0],
            [65.0, 20.0, 60.0],
        ],
        saturation_mean=0.72,
        brightness_mean=0.58,
    )


@pytest.fixture
def fixture_audio_profile_energetic():
    from veas.models.creative import AudioProfile

    return AudioProfile(
        bpm=128.0,
        beat_times=FIXTURE_BEAT_TIMES_128BPM,
        spectral_centroid_mean=4200.0,
        zcr_mean=0.12,
        energy_envelope=[0.3, 0.5, 0.8, 0.9, 0.7, 0.4],
        tempo_stability=0.05,
    )


@pytest.fixture
def fixture_audio_profile_slow():
    from veas.models.creative import AudioProfile

    return AudioProfile(
        bpm=70.0,
        beat_times=FIXTURE_BEAT_TIMES_70BPM,
        spectral_centroid_mean=1800.0,
        zcr_mean=0.04,
        energy_envelope=[0.1, 0.15, 0.2, 0.18, 0.12, 0.1],
        tempo_stability=0.04,
    )


@pytest.fixture
def fixture_motion_dynamic():
    from veas.models.creative import MotionProfile

    return MotionProfile(mean_magnitude=10.5, peak_magnitude=24.0, motion_class="dynamic")


@pytest.fixture
def fixture_motion_static():
    from veas.models.creative import MotionProfile

    return MotionProfile(mean_magnitude=0.5, peak_magnitude=0.9, motion_class="static")


@pytest.fixture
def fixture_motion_frantic():
    from veas.models.creative import MotionProfile

    return MotionProfile(mean_magnitude=22.0, peak_magnitude=50.0, motion_class="frantic")


@pytest.fixture
def fixture_motion_gentle():
    from veas.models.creative import MotionProfile

    return MotionProfile(mean_magnitude=2.5, peak_magnitude=6.0, motion_class="gentle")


@pytest.fixture
def fixture_shot_boundaries(fixture_dominant_palette):
    from veas.models.creative import ShotBoundary

    return [
        ShotBoundary(
            start_sec=0.0, end_sec=4.0, duration_sec=4.0, dominant_palette=fixture_dominant_palette
        ),
        ShotBoundary(
            start_sec=4.0, end_sec=8.0, duration_sec=4.0, dominant_palette=fixture_dominant_palette
        ),
        ShotBoundary(
            start_sec=8.0, end_sec=12.0, duration_sec=4.0, dominant_palette=fixture_dominant_palette
        ),
    ]


@pytest.fixture
def fixture_reference_analysis(
    fixture_shot_boundaries,
    fixture_audio_profile_energetic,
    fixture_motion_dynamic,
    fixture_dominant_palette,
):
    from veas.models.creative import ReferenceAnalysis

    return ReferenceAnalysis(
        source_path="/tmp/test_ref.mp4",
        duration_sec=60.0,
        shot_boundaries=fixture_shot_boundaries,
        audio=fixture_audio_profile_energetic,
        motion=fixture_motion_dynamic,
        palette=fixture_dominant_palette,
        avg_shot_duration_sec=3.0,
        cut_rhythm_class="fast",
    )


@pytest.fixture
def fixture_pacing_map():
    from veas.models.creative import PacingMap, PacingSegment

    return PacingMap(
        segments=[
            PacingSegment(
                start_sec=0.0,
                end_sec=20.0,
                cut_points=[2.0, 4.0, 8.0, 12.0, 16.0],
                rhythm_pattern="fast-paced",
                energy_level=0.5,
            ),
            PacingSegment(
                start_sec=20.0,
                end_sec=40.0,
                cut_points=[22.0, 26.0, 30.0, 34.0, 38.0],
                rhythm_pattern="fast-paced",
                energy_level=0.85,
            ),
            PacingSegment(
                start_sec=40.0,
                end_sec=60.0,
                cut_points=[44.0, 48.0, 52.0, 56.0],
                rhythm_pattern="cinematic",
                energy_level=0.7,
            ),
        ],
        total_duration_sec=60.0,
        beat_aligned=True,
        bpm=128.0,
    )


@pytest.fixture
def fixture_color_grade_profile():
    from veas.models.creative import ColorGradeProfile

    return ColorGradeProfile(
        mood="vibrant-pop",
        shadows_rgb=(0.02, 0.01, 0.03),
        midtones_rgb=(1.00, 1.02, 1.00),
        highlights_rgb=(1.10, 1.08, 1.05),
        saturation_scale=1.40,
        contrast_scale=1.05,
        lut_name="vibrant_pop.cube",
    )


@pytest.fixture
def fixture_subtitle_style_profile():
    from veas.models.creative import SubtitleStyleProfile

    return SubtitleStyleProfile(
        animation="kinetic-bounce",
        font_size_scale=1.1,
        color_hex="#FFFFFF",
        outline_weight=2.5,
        timing_lead_frames=3,
    )


@pytest.fixture
def fixture_creative_style_profile(
    fixture_reference_analysis,
    fixture_pacing_map,
    fixture_color_grade_profile,
    fixture_subtitle_style_profile,
):
    from veas.models.creative import CreativeStyleProfile

    return CreativeStyleProfile(
        reference_analysis=fixture_reference_analysis,
        pacing_map=fixture_pacing_map,
        color_grade=fixture_color_grade_profile,
        subtitle_style=fixture_subtitle_style_profile,
        director_notes="Mood: vibrant-pop | Rhythm: fast | Motion: dynamic",
    )
