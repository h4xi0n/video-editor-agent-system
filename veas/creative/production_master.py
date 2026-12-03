"""Production Master Engine: broadcast/cinema finishing profiles, BT.709 tagging, and pre-delivery audits."""

from __future__ import annotations

from typing import Dict, List, Optional

from veas.models.creative import (
    MasteringPreset,
    MasteringPresetName,
    ProductionAuditCheck,
    ProductionMasterPlan,
)
from veas.models.edl import TimelineEDL

MASTERING_PRESETS: Dict[MasteringPresetName, MasteringPreset] = {
    "social_1080p": MasteringPreset(
        name="social_1080p",
        container=".mp4",
        video_codec="libx264",
        pixel_format="yuv420p",
        crf=18,
        preset_speed="slow",
        profile_v="high",
        level_v="4.2",
        audio_codec="aac",
        audio_bitrate="256k",
        audio_sample_rate=48000,
        target_width=1920,
        target_height=1080,
        target_lufs=-14.0,
        true_peak_dbtp=-1.0,
        lra_lu=7.0,
        sharpen_strength=0.15,
        min_bitrate_bps=4_000_000,
        movflags_faststart=True,
    ),
    "social_reel_punchy": MasteringPreset(
        name="social_reel_punchy",
        container=".mp4",
        video_codec="libx264",
        pixel_format="yuv420p",
        crf=18,
        preset_speed="slow",
        profile_v="high",
        level_v="4.2",
        maxrate_bps=8_000_000,
        bufsize_bps=16_000_000,
        target_fps=30.0,
        audio_codec="aac",
        audio_bitrate="256k",
        audio_sample_rate=48000,
        target_width=1080,
        target_height=1920,
        target_lufs=-8.0,
        true_peak_dbtp=-1.0,
        lra_lu=7.0,
        sharpen_strength=0.15,
        min_bitrate_bps=4_000_000,
        movflags_faststart=True,
    ),
    "web_4k": MasteringPreset(
        name="web_4k",
        container=".mp4",
        video_codec="libx264",
        pixel_format="yuv420p",
        crf=18,
        preset_speed="slow",
        profile_v="high",
        level_v="5.1",
        audio_codec="aac",
        audio_bitrate="320k",
        audio_sample_rate=48000,
        target_width=3840,
        target_height=2160,
        target_lufs=-14.0,
        true_peak_dbtp=-1.0,
        lra_lu=7.0,
        sharpen_strength=0.15,
        min_bitrate_bps=15_000_000,
        movflags_faststart=True,
    ),
    "cinema_master": MasteringPreset(
        name="cinema_master",
        container=".mp4",
        video_codec="libx265",
        pixel_format="yuv420p10le",
        crf=15,
        preset_speed="slow",
        audio_codec="aac",
        audio_bitrate="320k",
        audio_sample_rate=48000,
        target_width=3840,
        target_height=2160,
        target_lufs=-23.0,
        true_peak_dbtp=-1.0,
        lra_lu=9.0,
        sharpen_strength=0.10,
        min_bitrate_bps=20_000_000,
        movflags_faststart=True,
    ),
    "prores_hq": MasteringPreset(
        name="prores_hq",
        container=".mov",
        video_codec="prores_ks",
        pixel_format="yuv422p10le",
        prores_profile=3,
        audio_codec="pcm_s24le",
        audio_bitrate=None,
        audio_sample_rate=48000,
        target_width=3840,
        target_height=2160,
        target_lufs=-23.0,
        true_peak_dbtp=-1.0,
        lra_lu=9.0,
        sharpen_strength=0.10,
        min_bitrate_bps=90_000_000,
        movflags_faststart=False,
    ),
}


class ProductionMaster:
    """Broadcast/cinema mastering planner and pre-delivery quality gate auditor."""

    def get_preset(self, name: MasteringPresetName) -> MasteringPreset:
        """Return a mastering preset specification by name."""
        if name not in MASTERING_PRESETS:
            raise ValueError(
                f"Unknown mastering preset '{name}'. Available: {list(MASTERING_PRESETS)}"
            )
        return MASTERING_PRESETS[name]

    def build_master_plan(
        self,
        preset_name: MasteringPresetName = "social_1080p",
        *,
        target_lufs: Optional[float] = None,
        sharpen: bool = True,
        use_cas: bool = True,
        edl: Optional[TimelineEDL] = None,
        task_id: str = "VEAS-04",
    ) -> ProductionMasterPlan:
        """Build a ProductionMasterPlan with video/audio finishing chains and encode args."""
        preset = self.get_preset(preset_name)
        lufs = float(target_lufs) if target_lufs is not None else preset.target_lufs

        v_parts: List[str] = []
        if sharpen and preset.sharpen_strength > 0.0:
            if use_cas:
                v_parts.append(f"cas=strength={preset.sharpen_strength:.2f}")
            else:
                v_parts.append(f"unsharp=5:5:{preset.sharpen_strength * 2:.2f}:5:5:0.0")
        v_parts.append("setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")
        video_filter_chain = ",".join(v_parts)

        audio_filter_chain = (
            f"highpass=f=60,"
            f"loudnorm=I={lufs:.1f}:TP={preset.true_peak_dbtp:.1f}:LRA={preset.lra_lu:.1f},"
            f"alimiter=limit=0.891:attack=5:release=50"
        )

        encode_args: List[str] = ["-c:v", preset.video_codec, "-pix_fmt", preset.pixel_format]
        if preset.crf is not None:
            encode_args.extend(["-crf", str(preset.crf)])
        if preset.preset_speed:
            encode_args.extend(["-preset", preset.preset_speed])
        if preset.profile_v:
            encode_args.extend(["-profile:v", preset.profile_v])
        if preset.level_v:
            encode_args.extend(["-level:v", preset.level_v])
        if preset.prores_profile is not None:
            encode_args.extend(["-profile:v", str(preset.prores_profile), "-vendor", "apl0"])
        if preset.maxrate_bps is not None:
            encode_args.extend(["-maxrate", str(preset.maxrate_bps)])
        if preset.bufsize_bps is not None:
            encode_args.extend(["-bufsize", str(preset.bufsize_bps)])
        if preset.target_fps is not None:
            encode_args.extend(["-r", f"{preset.target_fps:g}"])

        encode_args.extend(
            [
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
                "-c:a",
                preset.audio_codec,
                "-ar",
                str(preset.audio_sample_rate),
            ]
        )
        if preset.audio_bitrate:
            encode_args.extend(["-b:a", preset.audio_bitrate])
        if preset.movflags_faststart:
            encode_args.extend(["-movflags", "+faststart"])

        audit_checks: List[ProductionAuditCheck] = []
        passed = True
        if edl is not None:
            audit_checks = self.audit_edl(
                edl,
                preset_name=preset_name,
                target_lufs=lufs,
            )
            passed = all(c.status != "FAIL" for c in audit_checks)

        return ProductionMasterPlan(
            task_id=task_id,
            enabled=True,
            preset=preset_name,
            video_filter_chain=video_filter_chain,
            audio_filter_chain=audio_filter_chain,
            ffmpeg_encode_args=encode_args,
            audit_checks=audit_checks,
            passed=passed,
        )

    def audit_edl(
        self,
        edl: TimelineEDL,
        *,
        preset_name: MasteringPresetName = "social_1080p",
        target_lufs: Optional[float] = None,
        measured_lufs: Optional[float] = None,
        measured_true_peak: Optional[float] = None,
        estimated_bitrate_bps: Optional[int] = None,
    ) -> List[ProductionAuditCheck]:
        """Run deterministic pre-delivery quality gate checks on a TimelineEDL."""
        preset = self.get_preset(preset_name)
        lufs = float(target_lufs) if target_lufs is not None else preset.target_lufs
        checks: List[ProductionAuditCheck] = []

        # 1. Even dimensions check
        if (
            edl.target_width > 0
            and edl.target_height > 0
            and edl.target_width % 2 == 0
            and edl.target_height % 2 == 0
        ):
            checks.append(
                ProductionAuditCheck(
                    check_name="even_dimensions",
                    status="PASS",
                    detail=f"Dimensions {edl.target_width}x{edl.target_height} are even.",
                )
            )
        else:
            checks.append(
                ProductionAuditCheck(
                    check_name="even_dimensions",
                    status="FAIL",
                    detail=(
                        f"Dimensions {edl.target_width}x{edl.target_height} must be positive "
                        "and divisible by 2."
                    ),
                )
            )

        # 2. Valid FPS check
        if 0.0 < edl.target_fps <= 240.0:
            checks.append(
                ProductionAuditCheck(
                    check_name="valid_fps",
                    status="PASS",
                    detail=f"Target frame rate {edl.target_fps:.2f} fps is valid.",
                )
            )
        else:
            checks.append(
                ProductionAuditCheck(
                    check_name="valid_fps",
                    status="FAIL",
                    detail=f"Invalid target_fps={edl.target_fps}: must be in (0, 240].",
                )
            )

        # 3. Audio loudness & true peak check
        if measured_lufs is not None or measured_true_peak is not None:
            lufs_ok = measured_lufs is None or abs(measured_lufs - lufs) <= 1.0
            tp_ok = measured_true_peak is None or measured_true_peak <= -1.0
            if lufs_ok and tp_ok:
                checks.append(
                    ProductionAuditCheck(
                        check_name="audio_loudness_target",
                        status="PASS",
                        detail=(
                            f"Measured loudness ({measured_lufs} LUFS, TP={measured_true_peak} dBTP) "
                            f"within target {lufs:.1f} LUFS / <= -1.0 dBTP."
                        ),
                    )
                )
            else:
                checks.append(
                    ProductionAuditCheck(
                        check_name="audio_loudness_target",
                        status="FAIL",
                        detail=(
                            f"Loudness out of bounds: measured_lufs={measured_lufs} (target {lufs:.1f}±1.0), "
                            f"measured_true_peak={measured_true_peak} (max -1.0 dBTP)."
                        ),
                    )
                )
        elif -30.0 <= lufs <= -5.0:
            checks.append(
                ProductionAuditCheck(
                    check_name="audio_loudness_target",
                    status="PASS",
                    detail=f"Pre-render target {lufs:.1f} LUFS / {preset.true_peak_dbtp:.1f} dBTP configured.",
                )
            )
        else:
            checks.append(
                ProductionAuditCheck(
                    check_name="audio_loudness_target",
                    status="FAIL",
                    detail=f"Target LUFS {lufs:.1f} outside safe broadcast range [-30.0, -5.0].",
                )
            )

        # 4. Bitrate / CRF floor check
        if estimated_bitrate_bps is not None:
            if estimated_bitrate_bps >= preset.min_bitrate_bps:
                checks.append(
                    ProductionAuditCheck(
                        check_name="bitrate_crf_floor",
                        status="PASS",
                        detail=(
                            f"Estimated bitrate {estimated_bitrate_bps} bps >= floor "
                            f"{preset.min_bitrate_bps} bps."
                        ),
                    )
                )
            else:
                checks.append(
                    ProductionAuditCheck(
                        check_name="bitrate_crf_floor",
                        status="FAIL",
                        detail=(
                            f"Estimated bitrate {estimated_bitrate_bps} bps below floor "
                            f"{preset.min_bitrate_bps} bps."
                        ),
                    )
                )
        elif preset.crf is not None and preset.crf <= 20:
            checks.append(
                ProductionAuditCheck(
                    check_name="bitrate_crf_floor",
                    status="PASS",
                    detail=f"CRF {preset.crf} meets mastering quality floor (<= 20).",
                )
            )
        elif preset.prores_profile is not None:
            checks.append(
                ProductionAuditCheck(
                    check_name="bitrate_crf_floor",
                    status="PASS",
                    detail=f"ProRes profile {preset.prores_profile} meets mastering floor.",
                )
            )
        else:
            checks.append(
                ProductionAuditCheck(
                    check_name="bitrate_crf_floor",
                    status="WARN",
                    detail="Bitrate floor could not be verified without bitrate estimate.",
                )
            )

        return checks
