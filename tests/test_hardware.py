"""Unit tests for host hardware acceleration detection and encoding profile configuration."""

from unittest.mock import patch

from veas.utils.hardware import (
    build_hdr_to_sdr_filter,
    detect_hardware_encoders,
    ffmpeg_has_filter,
)


def test_hardware_nvenc():
    """Scenario 16: Mock FFmpeg output listing h264_nvenc -> selects NVENC with -preset p6 -cq 21."""
    mock_output = "Encoders:\n V..... h264_nvenc NVIDIA NVENC H.264 encoder\n V..... hevc_nvenc"

    with (
        patch("shutil.which", return_value="ffmpeg"),
        patch("subprocess.check_output", return_value=mock_output),
    ):
        profile = detect_hardware_encoders()
        assert profile.encoder == "h264_nvenc"
        assert profile.preset == "p6"
        assert profile.quality_flag == "-cq"
        assert profile.quality_val == "21"
        assert profile.hwaccel == "cuda"
        args = profile.to_ffmpeg_args()
        assert "-hwaccel" in args
        assert "h264_nvenc" in args


def test_hardware_videotoolbox():
    """Scenario 17: Mock Apple Silicon platform / h264_videotoolbox -> selects VideoToolbox with -q:v 65."""
    mock_output = "Encoders:\n V..... h264_videotoolbox VideoToolbox H.264 encoder"

    with (
        patch("shutil.which", return_value="ffmpeg"),
        patch("subprocess.check_output", return_value=mock_output),
        patch("platform.system", return_value="Darwin"),
    ):
        profile = detect_hardware_encoders()
        assert profile.encoder == "h264_videotoolbox"
        assert profile.quality_flag == "-q:v"
        assert profile.quality_val == "65"
        assert profile.hwaccel == "videotoolbox"


def test_hardware_cpu_fallback():
    """Scenario 18: No hardware encoders detected -> falls back to libx264 -crf 20 -preset medium."""
    mock_output = "Encoders:\n V..... libx264 H.264 / AVC / MPEG-4 AVC"

    with (
        patch("shutil.which", return_value="ffmpeg"),
        patch("subprocess.check_output", return_value=mock_output),
        patch("platform.system", return_value="Linux"),
    ):
        profile = detect_hardware_encoders()
        assert profile.encoder == "libx264"
        assert profile.preset == "medium"
        assert profile.quality_flag == "-crf"
        assert profile.quality_val == "20"
        assert profile.hwaccel is None
        args = profile.to_ffmpeg_args()
        assert "-hwaccel" not in args
        assert "libx264" in args


def test_ffmpeg_has_filter_and_hdr_zscale_fallback():
    """VEAS-01 #3A: Probes filter availability and falls back cleanly from zscale to colorspace."""
    with (
        patch("shutil.which", return_value="ffmpeg"),
        patch(
            "subprocess.check_output",
            return_value="Filters:\n ... zscale V->V Apply resizing\n ... hue V->V Adjust hue\n",
        ),
    ):
        assert ffmpeg_has_filter("zscale") is True
        assert ffmpeg_has_filter("drawtext") is False
        assert "zscale=t=linear" in build_hdr_to_sdr_filter()
        assert "tonemap=tonemap=mobius" in build_hdr_to_sdr_filter()

    with (
        patch("shutil.which", return_value="ffmpeg"),
        patch("subprocess.check_output", return_value="Filters:\n ... colorspace V->V\n"),
    ):
        assert ffmpeg_has_filter("zscale") is False
        assert build_hdr_to_sdr_filter() == "colorspace=all=bt709:iall=bt2020:fast=0"

    assert "zscale=" in build_hdr_to_sdr_filter(has_zscale=True)
    assert build_hdr_to_sdr_filter(has_zscale=False) == "colorspace=all=bt709:iall=bt2020:fast=0"
