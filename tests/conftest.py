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
