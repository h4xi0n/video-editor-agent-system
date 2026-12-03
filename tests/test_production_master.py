"""Unit tests for ProductionMaster: presets, BT.709 tagging, sharpening, loudness, and audit_edl."""

from pathlib import Path

import pytest

from veas.creative.production_master import MASTERING_PRESETS, ProductionMaster
from veas.models.edl import TimelineEDL, VideoSegment


@pytest.mark.parametrize(
    ("preset_name", "expected_vcodec", "expected_pixfmt", "expected_acodec", "faststart"),
    [
        ("social_1080p", "libx264", "yuv420p", "aac", True),
        ("web_4k", "libx264", "yuv420p", "aac", True),
        ("cinema_master", "libx265", "yuv420p10le", "aac", True),
        ("prores_hq", "prores_ks", "yuv422p10le", "pcm_s24le", False),
    ],
)
def test_master_presets_all_four(
    preset_name, expected_vcodec, expected_pixfmt, expected_acodec, faststart
):
    """All 4 mastering profiles emit expected codec, pix_fmt, audio codec, and BT.709 flags."""
    master = ProductionMaster()
    assert preset_name in MASTERING_PRESETS
    plan = master.build_master_plan(preset_name=preset_name)
    args_str = " ".join(plan.ffmpeg_encode_args)

    assert f"-c:v {expected_vcodec}" in args_str
    assert f"-pix_fmt {expected_pixfmt}" in args_str
    assert f"-c:a {expected_acodec}" in args_str
    assert "-ar 48000" in args_str
    assert "-color_primaries bt709" in args_str
    assert "-color_trc bt709" in args_str
    assert "-colorspace bt709" in args_str
    if faststart:
        assert "-movflags +faststart" in args_str
    else:
        assert "-movflags" not in args_str


def test_micro_sharpening_and_bt709_setparams():
    """Micro-sharpening emits cas/unsharp when enabled and omits when disabled."""
    master = ProductionMaster()
    p_cas = master.build_master_plan("social_1080p", sharpen=True, use_cas=True)
    assert "cas=strength=0.15" in p_cas.video_filter_chain
    assert "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709" in p_cas.video_filter_chain

    p_unsharp = master.build_master_plan("social_1080p", sharpen=True, use_cas=False)
    assert "unsharp=5:5:0.30:5:5:0.0" in p_unsharp.video_filter_chain

    p_off = master.build_master_plan("social_1080p", sharpen=False)
    assert "cas=" not in p_off.video_filter_chain
    assert "unsharp=" not in p_off.video_filter_chain
    assert "setparams=color_primaries=bt709" in p_off.video_filter_chain


@pytest.mark.parametrize("lufs", [-14.0, -16.0, -23.0])
def test_audio_mastering_loudnorm_and_alimiter(lufs):
    """Audio filter chain emits highpass=f=60, loudnorm at target LUFS, and alimiter ceiling."""
    master = ProductionMaster()
    plan = master.build_master_plan("social_1080p", target_lufs=lufs)
    assert f"highpass=f=60,loudnorm=I={lufs:.1f}:TP=-1.0:LRA=7.0,alimiter=limit=0.891" in plan.audio_filter_chain


def test_audit_edl_pass_and_fail_cases():
    """audit_edl catches odd dimensions, invalid FPS, and loudness/bitrate failures."""
    master = ProductionMaster()
    seg = VideoSegment(
        segment_id="s1",
        source_path=Path("clip.mp4"),
        in_point_sec=0.0,
        out_point_sec=5.0,
    )
    valid_edl = TimelineEDL(task_id="OK", target_width=1920, target_height=1080, target_fps=24.0, segments=[seg])
    plan_ok = master.build_master_plan("social_1080p", edl=valid_edl)
    assert plan_ok.passed is True
    assert all(c.status == "PASS" for c in plan_ok.audit_checks)

    odd_edl = TimelineEDL(task_id="ODD", target_width=1921, target_height=1080, target_fps=24.0, segments=[seg])
    checks_odd = master.audit_edl(odd_edl)
    assert any(c.check_name == "even_dimensions" and c.status == "FAIL" for c in checks_odd)

    bad_fps_edl = TimelineEDL(task_id="FPS", target_width=1920, target_height=1080, target_fps=0.0, segments=[seg])
    checks_fps = master.audit_edl(bad_fps_edl)
    assert any(c.check_name == "valid_fps" and c.status == "FAIL" for c in checks_fps)

    checks_tp = master.audit_edl(valid_edl, measured_lufs=-14.0, measured_true_peak=0.2)
    assert any(c.check_name == "audio_loudness_target" and c.status == "FAIL" for c in checks_tp)

    checks_br = master.audit_edl(valid_edl, preset_name="web_4k", estimated_bitrate_bps=1_000_000)
    assert any(c.check_name == "bitrate_crf_floor" and c.status == "FAIL" for c in checks_br)


def test_veas06_social_reel_punchy_mastering_preset() -> None:
    """VEAS-06 #11: social_reel_punchy preset emits 1080x1920, 30fps, 8M/16M, -8.0 LUFS."""
    from veas.creative.production_master import ProductionMaster

    master = ProductionMaster()
    preset = master.get_preset("social_reel_punchy")
    assert preset.target_width == 1080
    assert preset.target_height == 1920
    assert preset.target_fps == 30.0
    assert preset.maxrate_bps == 8_000_000
    assert preset.bufsize_bps == 16_000_000
    assert preset.target_lufs == -8.0

    plan = master.build_master_plan("social_reel_punchy")
    args = " ".join(plan.ffmpeg_encode_args)
    assert "-crf 18" in args
    assert "-maxrate 8000000" in args
    assert "-bufsize 16000000" in args
    assert "-r 30" in args
    assert "-b:a 256k" in args
    assert "loudnorm=I=-8.0:TP=-1.0:LRA=7.0" in plan.audio_filter_chain
